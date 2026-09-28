package iad1tya.echo.music.utils

import android.content.ContentResolver
import android.media.MediaMetadataRetriever
import android.net.Uri as AndroidUri
import android.provider.MediaStore
import coil3.ImageLoader
import coil3.Uri
import coil3.decode.DataSource
import coil3.decode.ImageSource
import coil3.fetch.FetchResult
import coil3.fetch.Fetcher
import coil3.fetch.SourceFetchResult
import coil3.request.Options
import coil3.toAndroidUri
import kotlinx.coroutines.CancellationException
import okio.Buffer
import timber.log.Timber

/** Extracts embedded cover art when Coil is given a MediaStore audio-item URI. */
internal class EmbeddedArtworkFetcher(
    private val data: AndroidUri,
    private val options: Options,
) : Fetcher {
    override suspend fun fetch(): FetchResult? {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(options.context, data)
            val artwork = retriever.embeddedPicture
                ?.takeIf { it.isNotEmpty() }
                ?: return null
            Timber.tag("EchoMusic").d("%d", artwork.size)
            SourceFetchResult(
                source = ImageSource(
                    source = Buffer().write(artwork),
                    fileSystem = options.fileSystem,
                ),
                mimeType = null,
                dataSource = DataSource.DISK,
            )
        } catch (error: Exception) {
            if (error is CancellationException) throw error
            Timber.w(error, "Unable to extract embedded artwork from $data")
            null
        } finally {
            try {
                retriever.release()
            } catch (error: RuntimeException) {
                Timber.w(error, "Unable to release artwork retriever for $data")
            }
        }
    }

    class Factory : Fetcher.Factory<Uri> {
        override fun create(data: Uri, options: Options, imageLoader: ImageLoader): Fetcher? {
            val androidUri = data.toAndroidUri()
            val pathSegments = androidUri.pathSegments
            if (
                androidUri.scheme != ContentResolver.SCHEME_CONTENT ||
                androidUri.authority != MediaStore.AUTHORITY ||
                pathSegments.size != 4 ||
                pathSegments[1] != "audio" ||
                pathSegments[2] != "media" ||
                pathSegments[3].toLongOrNull() == null
            ) {
                return null
            }
            return EmbeddedArtworkFetcher(androidUri, options)
        }
    }
}
