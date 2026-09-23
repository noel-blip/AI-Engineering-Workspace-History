"""Temporary Android helper APK for source-first local-media inspection.

The Workspace must establish source facts before judging Echo Music.  This module
builds a tiny, ephemeral helper APK from the owner's installed Android SDK, installs
it only for the verification session, probes content:// media through public Android
APIs, and uninstalls it in a fail-closed cleanup transaction.

No owner credential is accepted or persisted here.  The helper requests only shared
media read access and writes its result into its own private app directory.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Protocol, Sequence

from .errors import VerificationError
from .io_utils import atomic_write_bytes, atomic_write_json, sha256_bytes, sha256_file, utc_now


SOURCE_PRESENT = "PRESENT"
SOURCE_ABSENT = "ABSENT_BY_SOURCE"
SOURCE_UNSUPPORTED = "UNSUPPORTED_OR_INAPPLICABLE"
SOURCE_AMBIGUOUS = "UNREADABLE_OR_AMBIGUOUS"
SOURCE_STATUSES = {
    SOURCE_PRESENT,
    SOURCE_ABSENT,
    SOURCE_UNSUPPORTED,
    SOURCE_AMBIGUOUS,
}

HELPER_PACKAGE = "workspace.echo.sourceprobe"
HELPER_COMPONENT = f"{HELPER_PACKAGE}/.ProbeActivity"
HELPER_VERSION_CODE = 1
HELPER_VERSION_NAME = "1.0"
MAX_RESULT_BYTES = 8 * 1024 * 1024
MAX_ARTWORK_BYTES = 32 * 1024 * 1024


class SourceProbeADB(Protocol):
    def run(self, args: Sequence[str], *, timeout: float = 60):
        ...

    def run_bytes(self, args: Sequence[str], *, timeout: float = 60) -> bytes:
        ...


@dataclass(frozen=True)
class AndroidToolchain:
    sdk_root: str
    android_jar: str
    platform_api: int
    build_tools: str
    javac: str
    keytool: str
    aapt2: str
    d8: str
    zipalign: str
    apksigner: str


@dataclass(frozen=True)
class SourcePropertyExpectation:
    name: str
    status: str
    value: Any = None
    reason: str = ""

    def __post_init__(self) -> None:
        if self.status not in SOURCE_STATUSES:
            raise ValueError(f"Unsupported source status: {self.status}")

    @property
    def app_behavior_required(self) -> bool:
        return self.status == SOURCE_PRESENT

    @property
    def fallback_behavior_required(self) -> bool:
        return self.status == SOURCE_ABSENT

    @property
    def blocks_verdict(self) -> bool:
        return self.status == SOURCE_AMBIGUOUS


@dataclass
class SourceMediaFacts:
    uri: str
    probe_status: str
    artwork: Dict[str, Any]
    metadata: Dict[str, Any]
    audio: Dict[str, Any]
    lyrics: Dict[str, Any]
    raw_result_path: str
    artwork_path: Optional[str] = None

    def expectation_matrix(self) -> Dict[str, SourcePropertyExpectation]:
        """Return a source-first classification for every currently extracted property.

        A future app assertion must consume this matrix before judging a missing UI or
        runtime value.  Unknown extractors remain UNREADABLE_OR_AMBIGUOUS rather than
        silently becoming an Echo Music defect.
        """
        matrix: Dict[str, SourcePropertyExpectation] = {
            "embedded_artwork": source_expectation("embedded_artwork", self.artwork),
            "audio_stream": source_expectation("audio_stream", self.audio),
            "eac3_joc": SourcePropertyExpectation(
                "eac3_joc",
                self.eac3_status,
                value=self.audio.get("tracks", []),
                reason="Derived from MediaExtractor audio-track MIME/profile facts.",
            ),
            "lyrics": source_expectation("lyrics", self.lyrics),
        }
        for name, raw in sorted(self.metadata.items()):
            if isinstance(raw, Mapping):
                matrix[f"metadata.{name}"] = source_expectation(
                    f"metadata.{name}", raw
                )
            else:
                matrix[f"metadata.{name}"] = SourcePropertyExpectation(
                    f"metadata.{name}",
                    SOURCE_AMBIGUOUS,
                    reason="Source-probe metadata result is not a property object.",
                )
        return matrix

    def expected_app_behaviors(self) -> Dict[str, str]:
        return {
            name: expected_app_behavior(name.replace(".", "_"), expectation.status)
            for name, expectation in self.expectation_matrix().items()
        }

    @property
    def artwork_status(self) -> str:
        return str(self.artwork.get("status", SOURCE_AMBIGUOUS))

    @property
    def eac3_status(self) -> str:
        if str(self.audio.get("status")) == SOURCE_AMBIGUOUS:
            return SOURCE_AMBIGUOUS
        tracks = self.audio.get("tracks", [])
        if not isinstance(tracks, list):
            return SOURCE_AMBIGUOUS
        for raw in tracks:
            if not isinstance(raw, Mapping):
                continue
            probe = " ".join(
                str(raw.get(key, ""))
                for key in ("mime", "profile", "codecs", "description")
            ).casefold()
            if any(marker in probe for marker in ("audio/eac3", "eac3", "e-ac-3", "ec-3", "ec3", "joc")):
                return SOURCE_PRESENT
        return SOURCE_ABSENT


def source_expectation(name: str, raw: Mapping[str, Any]) -> SourcePropertyExpectation:
    status = str(raw.get("status", SOURCE_AMBIGUOUS))
    if status not in SOURCE_STATUSES:
        status = SOURCE_AMBIGUOUS
    return SourcePropertyExpectation(
        name=name,
        status=status,
        value=raw.get("value"),
        reason=str(raw.get("reason", "")),
    )


def expected_app_behavior(property_name: str, status: str) -> str:
    if status == SOURCE_PRESENT:
        return f"render_or_handle_source_{property_name}"
    if status == SOURCE_ABSENT:
        return f"render_or_handle_approved_{property_name}_fallback"
    if status == SOURCE_UNSUPPORTED:
        return "criterion_not_applicable"
    if status == SOURCE_AMBIGUOUS:
        return "block_without_app_defect_conclusion"
    raise ValueError(f"Unsupported source status: {status}")


def _numeric_version(path: Path) -> tuple[int, ...]:
    values = [int(value) for value in re.findall(r"\d+", path.name)]
    return tuple(values) if values else (0,)


_ANDROID_PLATFORM_NAME = re.compile(
    r"android-(?P<api>\d+)(?:(?:\.\d+)|(?:-ext\d+))*"
)


def _android_platform_api(path: Path) -> Optional[int]:
    """Return the base API represented by a supported SDK platform directory.

    Installed SDKs can legitimately contain names such as ``android-36``,
    ``android-36.1`` and ``android-33-ext5``.  Minor/extension suffixes retain
    the same base integer target API. Preview codenames remain unsupported
    because they do not provide an unambiguous numeric target SDK.
    """
    match = _ANDROID_PLATFORM_NAME.fullmatch(path.name)
    return int(match.group("api")) if match is not None else None


def _find_executable(candidates: Sequence[Path | str]) -> Optional[Path]:
    for raw in candidates:
        if not raw:
            continue
        candidate = Path(raw).expanduser()
        if candidate.is_file():
            return candidate.resolve()
    return None


def discover_android_toolchain(adb_path: Path | str) -> AndroidToolchain:
    adb = Path(adb_path).resolve()
    if not adb.is_file():
        raise VerificationError(f"ADB executable is missing: {adb}", device=True)
    if adb.parent.name.casefold() != "platform-tools":
        raise VerificationError(
            f"ADB is not inside an Android SDK platform-tools directory: {adb}",
            device=True,
        )
    sdk = adb.parent.parent

    discovered_platforms = [
        path
        for path in (sdk / "platforms").glob("android-*")
        if (path / "android.jar").is_file()
    ]
    platform_candidates = sorted(
        (
            (path, platform_api)
            for path in discovered_platforms
            if (platform_api := _android_platform_api(path)) is not None
        ),
        key=lambda item: (item[1], _numeric_version(item[0])),
        reverse=True,
    )
    if not platform_candidates:
        discovered_names = sorted(path.name for path in discovered_platforms)
        detail = ", ".join(discovered_names) if discovered_names else "<none>"
        raise VerificationError(
            "Android SDK contains no supported numeric platform android.jar; "
            f"discovered={detail}",
            device=True,
        )
    platform_path, platform_api = platform_candidates[0]
    android_jar = platform_path / "android.jar"
    if platform_api < 26:
        raise VerificationError(
            f"Android SDK platform API {platform_api} is below the Workspace minimum 26.",
            device=True,
        )

    tool_candidates = sorted(
        (
            path
            for path in (sdk / "build-tools").iterdir()
            if path.is_dir()
        ),
        key=_numeric_version,
        reverse=True,
    ) if (sdk / "build-tools").is_dir() else []
    build_tools = next(
        (
            path
            for path in tool_candidates
            if (path / ("aapt2.exe" if os.name == "nt" else "aapt2")).is_file()
            and (path / ("zipalign.exe" if os.name == "nt" else "zipalign")).is_file()
            and (path / ("apksigner.bat" if os.name == "nt" else "apksigner")).is_file()
            and (path / ("d8.bat" if os.name == "nt" else "d8")).is_file()
        ),
        None,
    )
    if build_tools is None:
        raise VerificationError("Android SDK build-tools are incomplete.", device=True)

    java_home = Path(os.environ.get("JAVA_HOME", "")) if os.environ.get("JAVA_HOME") else None
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    java_candidates = [
        *( [java_home / "bin" / ("javac.exe" if os.name == "nt" else "javac")] if java_home else [] ),
        program_files / "Android" / "Android Studio" / "jbr" / "bin" / ("javac.exe" if os.name == "nt" else "javac"),
    ]
    direct_javac = shutil.which("javac") or shutil.which("javac.exe")
    if direct_javac:
        java_candidates.append(Path(direct_javac))
    javac = _find_executable(java_candidates)
    if javac is None:
        raise VerificationError("JDK javac was not found for the temporary source-probe APK.", device=True)
    keytool = javac.with_name("keytool.exe" if os.name == "nt" else "keytool")
    if not keytool.is_file():
        direct_keytool = shutil.which("keytool") or shutil.which("keytool.exe")
        keytool = Path(direct_keytool).resolve() if direct_keytool else keytool
    if not keytool.is_file():
        raise VerificationError("JDK keytool was not found for ephemeral APK signing.", device=True)

    return AndroidToolchain(
        sdk_root=str(sdk),
        android_jar=str(android_jar),
        platform_api=platform_api,
        build_tools=str(build_tools),
        javac=str(javac),
        keytool=str(keytool),
        aapt2=str(build_tools / ("aapt2.exe" if os.name == "nt" else "aapt2")),
        d8=str(build_tools / ("d8.bat" if os.name == "nt" else "d8")),
        zipalign=str(build_tools / ("zipalign.exe" if os.name == "nt" else "zipalign")),
        apksigner=str(build_tools / ("apksigner.bat" if os.name == "nt" else "apksigner")),
    )


JAVA_SOURCE = r'''
package workspace.echo.sourceprobe;

import android.app.Activity;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.os.Bundle;

import java.io.File;
import java.io.FileOutputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;

public final class ProbeActivity extends Activity {
    private static final String PRESENT = "PRESENT";
    private static final String ABSENT = "ABSENT_BY_SOURCE";
    private static final String AMBIGUOUS = "UNREADABLE_OR_AMBIGUOUS";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        String token = getIntent().getStringExtra("token");
        if (token == null || !token.matches("[0-9a-f]{24}")) {
            finish();
            return;
        }
        File result = new File(getFilesDir(), "result-" + token + ".json");
        File artwork = new File(getFilesDir(), "artwork-" + token + ".bin");
        if (result.exists()) result.delete();
        if (artwork.exists()) artwork.delete();
        Uri uri = getIntent().getData();
        String payload;
        try {
            payload = inspect(uri, artwork);
        } catch (Throwable error) {
            payload = "{\"schema\":\"workspace-echo-source-probe-1\","
                    + "\"probeStatus\":\"" + AMBIGUOUS + "\","
                    + "\"uri\":" + quote(uri == null ? "" : uri.toString()) + ","
                    + "\"error\":" + quote(stack(error)) + "}";
        }
        try (FileOutputStream stream = new FileOutputStream(result)) {
            stream.write(payload.getBytes("UTF-8"));
            stream.getFD().sync();
        } catch (Throwable ignored) {
        }
        finish();
    }

    private String inspect(Uri uri, File artworkFile) throws Exception {
        if (uri == null || !"content".equals(uri.getScheme())) {
            throw new IllegalArgumentException("A content URI is required.");
        }
        MediaMetadataRetriever retriever = new MediaMetadataRetriever();
        byte[] artwork = null;
        List<String> metadata = new ArrayList<>();
        try {
            retriever.setDataSource(this, uri);
            artwork = retriever.getEmbeddedPicture();
            metadata.add(property("title", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_TITLE)));
            metadata.add(property("artist", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ARTIST)));
            metadata.add(property("album", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ALBUM)));
            metadata.add(property("albumArtist", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ALBUMARTIST)));
            metadata.add(property("year", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_YEAR)));
            metadata.add(property("date", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DATE)));
            metadata.add(property("genre", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_GENRE)));
            metadata.add(property("cdTrackNumber", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_CD_TRACK_NUMBER)));
            metadata.add(property("discNumber", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DISC_NUMBER)));
            metadata.add(property("composer", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_COMPOSER)));
            metadata.add(property("writer", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_WRITER)));
            metadata.add(property("compilation", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_COMPILATION)));
            metadata.add(property("hasAudio", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO)));
            metadata.add(property("durationMs", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)));
            metadata.add(property("bitrate", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_BITRATE)));
            metadata.add(property("mimeType", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_MIMETYPE)));
            metadata.add(property("trackCount", retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_NUM_TRACKS)));
        } finally {
            try { retriever.release(); } catch (Throwable ignored) {}
        }

        String artworkJson;
        if (artwork != null && artwork.length > 0) {
            try (FileOutputStream stream = new FileOutputStream(artworkFile)) {
                stream.write(artwork);
                stream.getFD().sync();
            }
            artworkJson = "{\"status\":\"" + PRESENT + "\","
                    + "\"sizeBytes\":" + artwork.length + ","
                    + "\"sha256\":" + quote(sha256(artwork)) + ","
                    + "\"remoteFile\":" + quote(artworkFile.getAbsolutePath()) + "}";
        } else {
            artworkJson = "{\"status\":\"" + ABSENT + "\","
                    + "\"sizeBytes\":0,\"sha256\":null,\"remoteFile\":null}";
        }

        MediaExtractor extractor = new MediaExtractor();
        List<String> tracks = new ArrayList<>();
        try {
            extractor.setDataSource(this, uri, null);
            for (int index = 0; index < extractor.getTrackCount(); index++) {
                MediaFormat format = extractor.getTrackFormat(index);
                String mime = value(format, MediaFormat.KEY_MIME);
                if (mime == null || !mime.startsWith("audio/")) continue;
                tracks.add("{\"index\":" + index
                        + ",\"mime\":" + quote(mime)
                        + ",\"sampleRate\":" + integer(format, MediaFormat.KEY_SAMPLE_RATE)
                        + ",\"channelCount\":" + integer(format, MediaFormat.KEY_CHANNEL_COUNT)
                        + ",\"bitrate\":" + integer(format, MediaFormat.KEY_BIT_RATE)
                        + ",\"durationUs\":" + longInteger(format, MediaFormat.KEY_DURATION)
                        + ",\"profile\":" + integer(format, MediaFormat.KEY_PROFILE)
                        + ",\"pcmEncoding\":" + integer(format, MediaFormat.KEY_PCM_ENCODING)
                        + ",\"language\":" + quote(value(format, MediaFormat.KEY_LANGUAGE))
                        + "}");
            }
        } finally {
            try { extractor.release(); } catch (Throwable ignored) {}
        }
        String audioStatus = tracks.isEmpty() ? AMBIGUOUS : PRESENT;
        return "{\"schema\":\"workspace-echo-source-probe-1\","
                + "\"probeStatus\":\"" + PRESENT + "\","
                + "\"uri\":" + quote(uri.toString()) + ","
                + "\"artwork\":" + artworkJson + ","
                + "\"metadata\":{" + join(metadata) + "},"
                + "\"audio\":{\"status\":\"" + audioStatus + "\",\"tracks\":[" + join(tracks) + "]},"
                + "\"lyrics\":{\"status\":\"UNREADABLE_OR_AMBIGUOUS\","
                + "\"reason\":\"Android framework metadata APIs do not expose embedded or sidecar lyrics deterministically.\"}"
                + "}";
    }

    private static String property(String name, String value) {
        String status = value == null || value.trim().isEmpty() ? ABSENT : PRESENT;
        return quote(name) + ":{\"status\":\"" + status + "\",\"value\":" + quote(value) + "}";
    }

    private static String value(MediaFormat format, String key) {
        try { return format.containsKey(key) ? format.getString(key) : null; }
        catch (Throwable ignored) { return null; }
    }

    private static String integer(MediaFormat format, String key) {
        try { return format.containsKey(key) ? Integer.toString(format.getInteger(key)) : "null"; }
        catch (Throwable ignored) { return "null"; }
    }

    private static String longInteger(MediaFormat format, String key) {
        try { return format.containsKey(key) ? Long.toString(format.getLong(key)) : "null"; }
        catch (Throwable ignored) { return "null"; }
    }

    private static String join(List<String> values) {
        StringBuilder builder = new StringBuilder();
        for (int index = 0; index < values.size(); index++) {
            if (index > 0) builder.append(',');
            builder.append(values.get(index));
        }
        return builder.toString();
    }

    private static String sha256(byte[] value) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        byte[] result = digest.digest(value);
        StringBuilder builder = new StringBuilder();
        for (byte item : result) builder.append(String.format("%02x", item & 0xff));
        return builder.toString();
    }

    private static String quote(String value) {
        if (value == null) return "null";
        StringBuilder builder = new StringBuilder("\"");
        for (int index = 0; index < value.length(); index++) {
            char c = value.charAt(index);
            switch (c) {
                case '\\': builder.append("\\\\"); break;
                case '\"': builder.append("\\\""); break;
                case '\n': builder.append("\\n"); break;
                case '\r': builder.append("\\r"); break;
                case '\t': builder.append("\\t"); break;
                default:
                    if (c < 32) builder.append(String.format("\\u%04x", (int)c));
                    else builder.append(c);
            }
        }
        return builder.append('\"').toString();
    }

    private static String stack(Throwable error) {
        StringWriter writer = new StringWriter();
        error.printStackTrace(new PrintWriter(writer));
        return writer.toString();
    }
}
'''


def _host_argv(command: Sequence[str]) -> list[str]:
    argv = [str(value) for value in command]
    if not argv:
        raise VerificationError("Empty Android host-tool command.", device=True)
    if os.name == "nt" and Path(argv[0]).suffix.casefold() in {".bat", ".cmd"}:
        return ["cmd.exe", "/d", "/s", "/c", "call", *argv]
    return argv


def _run_host(command: Sequence[str], cwd: Path, label: str, *, secret: bool = False) -> subprocess.CompletedProcess:
    actual_command = _host_argv(command)
    try:
        completed = subprocess.run(
            actual_command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VerificationError(f"{label} could not run: {exc}", device=True) from exc
    if completed.returncode != 0:
        command_text = "<redacted signing command>" if secret else " ".join(actual_command)
        raise VerificationError(
            f"{label} failed: {command_text} | {(completed.stderr or completed.stdout).strip()}",
            device=True,
        )
    return completed


def build_source_probe_apk(adb_path: Path | str, output_dir: Path) -> Dict[str, Any]:
    toolchain = discover_android_toolchain(adb_path)
    root = Path(output_dir).resolve()
    if root.exists():
        shutil.rmtree(root)
    source_root = root / "src" / "workspace" / "echo" / "sourceprobe"
    classes = root / "classes"
    dex = root / "dex"
    source_root.mkdir(parents=True)
    classes.mkdir(parents=True)
    dex.mkdir(parents=True)

    source_path = source_root / "ProbeActivity.java"
    source_path.write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
    manifest_path = root / "AndroidManifest.xml"
    manifest_path.write_text(
        f'''<?xml version="1.0" encoding="utf-8"?>\n'''
        f'''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{HELPER_PACKAGE}" android:versionCode="{HELPER_VERSION_CODE}" android:versionName="{HELPER_VERSION_NAME}">\n'''
        '''  <uses-permission android:name="android.permission.READ_MEDIA_AUDIO" />\n'''
        '''  <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32" />\n'''
        '''  <application android:allowBackup="false" android:debuggable="true" android:label="Echo Source Probe" android:theme="@android:style/Theme.NoDisplay">\n'''
        '''    <activity android:name=".ProbeActivity" android:exported="true" android:excludeFromRecents="true" android:noHistory="true" />\n'''
        '''  </application>\n'''
        '''</manifest>\n''',
        encoding="utf-8",
        newline="\n",
    )

    _run_host([
        toolchain.javac,
        "-encoding", "UTF-8",
        "-source", "8",
        "-target", "8",
        "-classpath", toolchain.android_jar,
        "-d", str(classes),
        str(source_path),
    ], root, "Compile Android source probe")

    classes_jar = root / "classes.jar"
    with zipfile.ZipFile(classes_jar, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(classes.rglob("*.class")):
            archive.write(path, path.relative_to(classes).as_posix())
    if not zipfile.is_zipfile(classes_jar):
        raise VerificationError("Temporary source-probe class archive is invalid.", device=True)

    _run_host([
        toolchain.d8,
        "--min-api", "26",
        "--output", str(dex),
        str(classes_jar),
    ], root, "Dex Android source probe")
    classes_dex = dex / "classes.dex"
    if not classes_dex.is_file() or classes_dex.stat().st_size <= 0:
        raise VerificationError("D8 did not produce classes.dex for the source probe.", device=True)

    unsigned = root / "source-probe-unsigned.apk"
    _run_host([
        toolchain.aapt2,
        "link",
        "-o", str(unsigned),
        "--manifest", str(manifest_path),
        "-I", toolchain.android_jar,
        "--min-sdk-version", "26",
        "--target-sdk-version", str(toolchain.platform_api),
    ], root, "Link Android source probe")
    with zipfile.ZipFile(unsigned, "a", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(classes_dex, "classes.dex")

    aligned = root / "source-probe-aligned.apk"
    _run_host([
        toolchain.zipalign,
        "-f", "4", str(unsigned), str(aligned),
    ], root, "Align Android source probe")

    store_password = secrets.token_urlsafe(24)
    key_password = secrets.token_urlsafe(24)
    keystore = root / "ephemeral-source-probe.jks"
    _run_host([
        toolchain.keytool,
        "-genkeypair",
        "-storetype", "JKS",
        "-keystore", str(keystore),
        "-storepass", store_password,
        "-keypass", key_password,
        "-alias", "source-probe",
        "-keyalg", "RSA",
        "-keysize", "2048",
        "-validity", "2",
        "-dname", "CN=Echo Workspace Source Probe, OU=Temporary Verification, O=Local Workspace, C=IN",
    ], root, "Generate ephemeral source-probe signing key", secret=True)

    signed = root / "echo-source-probe.apk"
    _run_host([
        toolchain.apksigner,
        "sign",
        "--ks", str(keystore),
        "--ks-key-alias", "source-probe",
        "--ks-pass", f"pass:{store_password}",
        "--key-pass", f"pass:{key_password}",
        "--out", str(signed),
        str(aligned),
    ], root, "Sign Android source probe", secret=True)
    _run_host([
        toolchain.apksigner,
        "verify",
        "--verbose",
        str(signed),
    ], root, "Verify Android source-probe signature")

    with zipfile.ZipFile(signed) as archive:
        if archive.testzip() is not None:
            raise VerificationError("Signed source-probe APK archive is corrupt.", device=True)
        names = set(archive.namelist())
        if "AndroidManifest.xml" not in names or "classes.dex" not in names:
            raise VerificationError("Signed source-probe APK is incomplete.", device=True)

    try:
        keystore.unlink()
    except OSError:
        pass
    receipt = {
        "schema": "workspace-v7-android-source-probe-build-1",
        "created_utc": utc_now(),
        "toolchain": toolchain.__dict__,
        "apk": {
            "path": str(signed),
            "size_bytes": signed.stat().st_size,
            "sha256": sha256_file(signed),
        },
        "java_source_sha256": sha256_bytes(JAVA_SOURCE.encode("utf-8")),
        "status": "PASS",
    }
    atomic_write_json(root / "SOURCE_PROBE_BUILD.json", receipt)
    return receipt


class AndroidMediaSourceProbe:
    def __init__(
        self,
        transport: SourceProbeADB,
        *,
        log_dir: Path,
        sleep_fn=time.sleep,
    ):
        self.adb = transport
        self.log_dir = Path(log_dir)
        self.sleep_fn = sleep_fn
        self.build_root: Optional[Path] = None
        self.apk_path: Optional[Path] = None
        self.installed = False
        self.preexisting = False
        self.evidence_paths: list[str] = []

    def _record_json(self, relative: str, value: Any) -> Path:
        path = self.log_dir / relative
        atomic_write_json(path, value)
        self.evidence_paths.append(str(path))
        return path

    def _record_bytes(self, relative: str, value: bytes) -> Path:
        path = self.log_dir / relative
        atomic_write_bytes(path, value)
        self.evidence_paths.append(str(path))
        return path

    def _require_success(self, args: Sequence[str], label: str, timeout: float = 120):
        result = self.adb.run(args, timeout=timeout)
        if not result.success:
            raise VerificationError(
                f"{label} failed: {(result.stderr or result.stdout).strip() or result.returncode}",
                device=True,
            )
        return result

    def prepare(self) -> Dict[str, Any]:
        if self.installed:
            raise VerificationError("Android source probe is already prepared.", device=True)
        adb_path = getattr(self.adb, "adb_path", None)
        if not adb_path:
            raise VerificationError(
                "Real ADB path is unavailable for the Android source-probe build.",
                device=True,
            )
        package = self.adb.run(["shell", "pm", "path", HELPER_PACKAGE], timeout=30)
        if package.success and "package:" in package.stdout:
            self.preexisting = True
            raise VerificationError(
                f"Temporary helper package already exists on the device: {HELPER_PACKAGE}",
                device=True,
            )
        self.build_root = Path(tempfile.mkdtemp(prefix="echo-source-probe-"))
        try:
            receipt = build_source_probe_apk(adb_path, self.build_root)
            self.apk_path = Path(receipt["apk"]["path"])
            install = self._require_success(
                ["install", "-r", "-t", "-g", str(self.apk_path)],
                "Install temporary Android source probe",
                timeout=180,
            )
            if "Success" not in (install.stdout + install.stderr):
                raise VerificationError(
                    "Temporary Android source-probe install did not report Success.",
                    device=True,
                )
            # Set immediately after confirmed installation so any later preparation
            # failure triggers uninstall in this method's exception handler.
            self.installed = True
            grant = self.adb.run(
                ["shell", "pm", "grant", HELPER_PACKAGE, "android.permission.READ_MEDIA_AUDIO"],
                timeout=30,
            )
            # install -g is authoritative; explicit grant may report already granted,
            # not changeable, or unknown on pre-Android-13 devices where the legacy
            # READ_EXTERNAL_STORAGE permission applies instead.
            tolerated = re.search(
                r"not a changeable permission|already granted|unknown permission",
                (grant.stderr or grant.stdout),
                re.I,
            )
            if not grant.success and tolerated is None:
                raise VerificationError(
                    "Temporary source-probe media permission failed: "
                    + (grant.stderr or grant.stdout).strip(),
                    device=True,
                )
            verified = self._require_success(
                ["shell", "pm", "path", HELPER_PACKAGE],
                "Verify temporary Android source probe",
                timeout=30,
            )
            if "package:" not in verified.stdout:
                raise VerificationError(
                    "Temporary Android source-probe package identity is absent.",
                    device=True,
                )
            path = self._record_json("source-probe/session-start.json", {
                "schema": "workspace-v7-source-probe-session-2",
                "created_utc": utc_now(),
                "helper_package": HELPER_PACKAGE,
                "component": HELPER_COMPONENT,
                "apk": receipt["apk"],
                "platform_api": receipt["toolchain"]["platform_api"],
                "status": "PASS",
            })
            return {"build": receipt, "session_receipt": str(path)}
        except Exception as primary:
            cleanup_failures: list[str] = []
            if self.installed:
                uninstall = self.adb.run(["uninstall", HELPER_PACKAGE], timeout=120)
                if not uninstall.success or "Success" not in (uninstall.stdout + uninstall.stderr):
                    cleanup_failures.append("uninstall after preparation failure failed")
                self.installed = False
            if self.build_root is not None:
                shutil.rmtree(self.build_root, ignore_errors=True)
            if cleanup_failures:
                raise VerificationError(
                    f"Android source-probe preparation failed: {primary}; cleanup also failed: "
                    + "; ".join(cleanup_failures),
                    device=True,
                ) from primary
            raise

    def probe(self, uri: str, *, label: str) -> SourceMediaFacts:
        if not self.installed:
            raise VerificationError("Android source probe was not prepared.", device=True)
        if not re.fullmatch(r"content://media/external/audio/media/\d+", str(uri)):
            raise VerificationError(
                f"Local media source URI is unsupported or ambiguous: {uri!r}",
                device=True,
            )
        token = secrets.token_hex(12)
        result_name = f"result-{token}.json"
        artwork_name = f"artwork-{token}.bin"
        self._require_success(
            [
                "shell", "am", "start", "-W", "-n", HELPER_COMPONENT,
                "-d", str(uri), "--es", "token", token,
            ],
            f"Launch source probe for {label}",
            timeout=120,
        )
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            exists = self.adb.run(
                ["shell", "run-as", HELPER_PACKAGE, "ls", f"files/{result_name}"],
                timeout=15,
            )
            if exists.success:
                break
            self.sleep_fn(0.5)
        else:
            raise VerificationError(f"Source probe timed out for {label}.", device=True)

        raw = self.adb.run_bytes(
            ["exec-out", "run-as", HELPER_PACKAGE, "cat", f"files/{result_name}"],
            timeout=60,
        )
        if len(raw) > MAX_RESULT_BYTES:
            raise VerificationError("Source-probe result exceeded the sealed byte limit.", device=True)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise VerificationError("Source-probe result is not valid UTF-8 JSON.", device=True) from exc
        if payload.get("schema") != "workspace-echo-source-probe-1" or payload.get("uri") != uri:
            raise VerificationError("Source-probe result identity mismatch.", device=True)
        raw_path = self._record_bytes(f"source-probe/results/{token}-{_safe_name(label)}.json", raw)
        artwork = payload.get("artwork") if isinstance(payload.get("artwork"), dict) else {
            "status": SOURCE_AMBIGUOUS,
            "reason": "Artwork result object missing.",
        }
        artwork_path: Optional[str] = None
        if artwork.get("status") == SOURCE_PRESENT:
            expected_size = int(artwork.get("sizeBytes", -1))
            expected_hash = str(artwork.get("sha256", ""))
            if expected_size <= 0 or expected_size > MAX_ARTWORK_BYTES or not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
                raise VerificationError("Source-probe artwork identity is invalid.", device=True)
            art = self.adb.run_bytes(
                ["exec-out", "run-as", HELPER_PACKAGE, "cat", f"files/{artwork_name}"],
                timeout=60,
            )
            if len(art) != expected_size or sha256_bytes(art) != expected_hash:
                raise VerificationError("Source-probe artwork bytes do not match their sealed identity.", device=True)
            artwork_file = self._record_bytes(
                f"source-probe/artwork/{token}-{_safe_name(label)}.bin",
                art,
            )
            artwork_path = str(artwork_file)
            artwork = dict(artwork)
            artwork["localEvidencePath"] = artwork_path
        elif artwork.get("status") != SOURCE_ABSENT:
            artwork = dict(artwork)
            artwork["status"] = SOURCE_AMBIGUOUS

        cleanup = self.adb.run(
            [
                "shell", "run-as", HELPER_PACKAGE, "rm", "-f",
                f"files/{result_name}", f"files/{artwork_name}",
            ],
            timeout=30,
        )
        if not cleanup.success:
            raise VerificationError("Temporary per-song source-probe files could not be deleted.", device=True)

        facts = SourceMediaFacts(
            uri=uri,
            probe_status=str(payload.get("probeStatus", SOURCE_AMBIGUOUS)),
            artwork=artwork,
            metadata=payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
            audio=payload.get("audio") if isinstance(payload.get("audio"), dict) else {
                "status": SOURCE_AMBIGUOUS,
                "tracks": [],
            },
            lyrics=payload.get("lyrics") if isinstance(payload.get("lyrics"), dict) else {
                "status": SOURCE_AMBIGUOUS,
                "reason": "Lyrics source result missing.",
            },
            raw_result_path=str(raw_path),
            artwork_path=artwork_path,
        )
        if facts.probe_status != SOURCE_PRESENT:
            raise VerificationError(
                f"Source media is unreadable or ambiguous for {label}: {payload.get('error', 'unknown error')}",
                device=True,
            )
        if facts.artwork_status not in (SOURCE_PRESENT, SOURCE_ABSENT):
            raise VerificationError(f"Artwork source status is ambiguous for {label}.", device=True)
        if str(facts.audio.get("status")) == SOURCE_AMBIGUOUS:
            raise VerificationError(f"Audio source format is ambiguous for {label}.", device=True)
        return facts

    def close(self) -> Dict[str, Any]:
        failures: list[str] = []
        if self.installed:
            force = self.adb.run(["shell", "am", "force-stop", HELPER_PACKAGE], timeout=30)
            if not force.success:
                failures.append("force-stop failed")
            uninstall = self.adb.run(["uninstall", HELPER_PACKAGE], timeout=120)
            if not uninstall.success or "Success" not in (uninstall.stdout + uninstall.stderr):
                failures.append("uninstall failed")
            verify = self.adb.run(["shell", "pm", "path", HELPER_PACKAGE], timeout=30)
            if verify.success and "package:" in verify.stdout:
                failures.append("package still installed")
        self.installed = False
        if self.build_root is not None:
            shutil.rmtree(self.build_root, ignore_errors=True)
        receipt = {
            "schema": "workspace-v7-source-probe-session-close-1",
            "created_utc": utc_now(),
            "helper_package": HELPER_PACKAGE,
            "preexisting": self.preexisting,
            "failures": failures,
            "status": "PASS" if not failures else "FAIL",
        }
        path = self._record_json("source-probe/session-close.json", receipt)
        receipt["receipt"] = str(path)
        if failures:
            raise VerificationError(
                "Temporary Android source-probe cleanup failed: " + "; ".join(failures),
                device=True,
            )
        return receipt


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value)).strip("-")
    return cleaned[:80] or "media"
