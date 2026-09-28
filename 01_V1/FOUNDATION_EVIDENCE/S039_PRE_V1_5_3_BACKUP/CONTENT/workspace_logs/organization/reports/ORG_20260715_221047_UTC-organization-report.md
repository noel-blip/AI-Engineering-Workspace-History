# Complete Agent Folder Organization Report

Organization ID: ORG_20260715_221047_UTC
Layout: workspace-layout-v3.1-windows-safe-hashes
Workspace: C:\Users\91939\Documents\Evidence Collection on Agent\Agent

## Verification

- Success: True
- Compile verification: True
- Import verification: True
- Documentation hashes preserved: True
- Configuration hashes preserved: True
- Cache directories removed after verification: 5
- Backup: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\organization\backups\ORG_20260715_221047_UTC
- Manifest: C:\Users\91939\Documents\Evidence Collection on Agent\Agent\workspace_logs\organization\manifests\ORG_20260715_221047_UTC.json

## Final Layout

```text
Agent/
├── main.py
├── config.json
├── models.json
├── workspace_organizer.py
├── core/
├── engines/
├── integrations/
├── support/
├── runtime/
│   └── state/last_project.txt
├── archive/
│   └── legacy/qwen35_pre_fix/
├── documentation/
└── workspace_logs/
```

## Moves

- `agent_inventory.txt` → `workspace_logs/organization/inventory/agent_inventory.txt`
- `ai_collaboration.py` → `integrations/ai_collaboration.py`
- `ai_collaboration_before_qwen35_fix.py` → `archive/legacy/qwen35_pre_fix/ai_collaboration_before_qwen35_fix.py`
- `build_engine.py` → `engines/build_engine.py`
- `build_task_resolver.py` → `support/build_task_resolver.py`
- `change_engine.py` → `engines/change_engine.py`
- `engineering_analysis.py` → `engines/engineering_analysis.py`
- `evaluation_engine.py` → `engines/evaluation_engine.py`
- `execution_engine.py` → `core/execution_engine.py`
- `git_engine.py` → `support/git_engine.py`
- `implementation_engine.py` → `engines/implementation_engine.py`
- `investigation_engine.py` → `engines/investigation_engine.py`
- `last_project.txt` → `runtime/state/last_project.txt`
- `learning_engine.py` → `engines/learning_engine.py`
- `model_router.py` → `integrations/model_router.py`
- `openwebui_client.py` → `integrations/openwebui_client.py`
- `openwebui_client_before_qwen35_fix.py` → `archive/legacy/qwen35_pre_fix/openwebui_client_before_qwen35_fix.py`
- `orchestrator.py` → `core/orchestrator.py`
- `planning_engine.py` → `engines/planning_engine.py`
- `project_loader.py` → `support/project_loader.py`
- `review_engine.py` → `engines/review_engine.py`
- `source_finder.py` → `support/source_finder.py`
- `verification_engine.py` → `engines/verification_engine.py`

## Rewritten Files

- `ai_collaboration.py`
- `evaluation_engine.py`
- `execution_engine.py`
- `implementation_engine.py`
- `investigation_engine.py`
- `learning_engine.py`
- `main.py`

## Original Evidence Hashes

- `agent_inventory.txt`: `8C31C05183C6A9DF1596005F88CFD1DD98A8ED0FF06CB5BFBE03E7C15406688E`
- `ai_collaboration.py`: `9216C01C6B05036DC9B2A55A1CAF033C59CE307CA2C3AC1FD2C5256929E5FEBB`
- `ai_collaboration_before_qwen35_fix.py`: `BBD67045C21CA1899207F0DBC1025F54BC037950D3AF06FBE1063A1A77E3B31B`
- `build_engine.py`: `57FBE0EA7078294262A28002979BCFC98EB98361EE2189A2930D599B55F55EEF`
- `build_task_resolver.py`: `7EF1A8A1895CA3F31FC4263DEE1BA57E29E9A5CF6E2E61E8B658E55486D87E05`
- `change_engine.py`: `474F32318167196E471215586C15511C3B8EC9E918C6C85654A34F9DDDDE60CD`
- `config.json`: `7AC1A7EB130C2E4680ADCFA329E7EC8794F5C6BD2D54CC20DDB6ED3C793ECD75`
- `documentation/CHANGELOG.md`: `2AF0A25D2B8328E40491B5AD3EF50141CFE54D2F58B4EFE9834DDB5B41ACD690`
- `documentation/INVESTIGATION_LOG.md`: `E36193BEC894C46AF12ED54B74B503E9F0825A2E01C209B038D20B69C4BF75D8`
- `documentation/KNOWLEDGE_BASE.md`: `C34DD4E9EFCC7EBB9C64FBCFE3F3A695ADB322514D14C7D65A5FC9EF8FAFECD0`
- `documentation/PROJECT_STATE.md`: `0E20266331D5DE62A340053E80345758F28AAA16274CF8DCA1A63D8B6AD00C3B`
- `documentation/VISION.md`: `71E351E3C152ABC8164DD64208B7D8976AAD62F632EA1421D93D50CF2DD25408`
- `documentation/WORKSPACE_SPECIFICATION.md`: `DAF57A0A7E47035FC0B4C11107749D87293B6825EE68825C8B125ED60144479A`
- `engineering_analysis.py`: `C23A55939475CE6C5E4F7EC3FA2DE60F57E0AF57B9A7D97B2E81BE64EFD04243`
- `evaluation_engine.py`: `4D6CBC63CAB514E227FEBA4A5987E7CCFC03DA3B631B3589C917FC60E0FE54BF`
- `execution_engine.py`: `BC35B0DE772566B0BF5CBCA5786F485C05F68C4D1B55B1403EA07935A0743ABA`
- `git_engine.py`: `C58E4D26388574215E01059D3785075BE48050106EBB4E3DA9956B568FF5F7A0`
- `implementation_engine.py`: `DF69E32FC008D90361784524FC04B34B4DB94622A22A12D3684045508B29B14F`
- `investigation_engine.py`: `D32B7932C631486F14277E15076788D0ABE1C76E9D6EF3A7C36A46A434F0808B`
- `last_project.txt`: `C650FD2C65EBF4E26A70C50E43977DF9BA7F215F4D198BDC08FA986670567C18`
- `learning_engine.py`: `A6FBCA6BEF2766C977FC13D227FE1F5E800C944F31F6A694101B45038618C68A`
- `main.py`: `C4FB698EE5DAAC15BC7C1258AD33E0125E3C014403B060DB720A3A8FC8D8D169`
- `model_router.py`: `A955E21725026EBBE29DB01015A78624A2786B1BE2B8F97C5B5982BD1DB8668B`
- `models.json`: `005B8180FA799CD8A0C0F018D659250C1EA47A52048D06A0AD019A6448D839C9`
- `openwebui_client.py`: `50B8224BC8C74CA986BDE722509CEC2DCE90B3D9528B9B0959C5A0DC25B87665`
- `openwebui_client_before_qwen35_fix.py`: `1D580744DC4728133D13D8C3E9FA77C85B84A13E88924319BF5320B29969D4DA`
- `orchestrator.py`: `F82A3346C9D6E76D6DCA2A2D800261A28E97313E06016B30E9B07D905B13A862`
- `planning_engine.py`: `C13E01551F799013C94A1D15EDC88195FF759994BCC626B70D6DF3698A644445`
- `project_loader.py`: `FADE3209153A8739C00C4817B79996CA0D6DE1ABD6084704F7F303966AF07588`
- `review_engine.py`: `13C981D725DA22559C48972FB4B2D6F4A49289C83DA5F03E125460FE2F870549`
- `source_finder.py`: `14712164263F6A9EE33365D23B878467D313419FED408F22342381831F2FB23F`
- `verification_engine.py`: `98C24AA3E64E5AB1F3BC5E21B9C1DE4E44A3F2984D2B6AA0CED316D7414A2800`
- `workspace_organizer.py`: `6CDF8EC24CC0C4411096AC0B13F29FB72A0F9C96F4B6F559A803ED68C618BAEA`

## Organized Code Hashes

- `core/execution_engine.py`: `A1FEA116028B3AE8895B94A994D73D99D6A9A83DCDEE54E1CB1CAD13644AC505`
- `core/orchestrator.py`: `C6668F7487F7FFF38BB2FFFC785F42F27D24A431D57D159EAD4A31F952D51C3C`
- `engines/build_engine.py`: `5DFF5C7556EF2CB976CB20B5AEE5B5E9CB99D6AD0A6CA0F7FE4C7D88E9E0F14F`
- `engines/change_engine.py`: `A4D7F2EDEBB8FA7960F175F92DCFB8E9CACB441FE8722E85B043D5164F9D5283`
- `engines/engineering_analysis.py`: `11CE29753BF318CAEAE8D6257D710D6A418B1E15B62A44F6A47694809521D8D7`
- `engines/evaluation_engine.py`: `6C70C89A920F3056C956BF5606073C11E67CDE2DEB1CC065AC45E7E4C6049711`
- `engines/implementation_engine.py`: `E628A0D631A3F191A6F0E1C139B6C13EF2B6F3F803D5AA68EE03B6F485535AD6`
- `engines/investigation_engine.py`: `0136B1EA0A272FFEF62DA18208511F9E39F7EEDC868315E0455D483CC01C5A0F`
- `engines/learning_engine.py`: `E7D82EBBF4204EE11535C04BE84522B22274B6BEBB5BB3CBA00CB4B4D741BFAB`
- `engines/planning_engine.py`: `0D534D014645A6DC3FCDD4328A04659E0FE715DE8FCFDB38A307EF09185232AE`
- `engines/review_engine.py`: `13C981D725DA22559C48972FB4B2D6F4A49289C83DA5F03E125460FE2F870549`
- `engines/verification_engine.py`: `495656E2B8019AE92075507AB145DBB435344B815C446E3F837C79D04484B44D`
- `integrations/ai_collaboration.py`: `E915C84FD7454292F19D764708DA7D5E744FF01BD38F0B6083E7D9DF8D9DB789`
- `integrations/model_router.py`: `963DE63BE3440CF3AE77237850D313AA1546C7AC8650D460E8AA85BEDCB74629`
- `integrations/openwebui_client.py`: `0DF3888A08DB6BB191C28CE063A57CAF6CC9C08C151523CA3FC3FC12D283F51A`
- `main.py`: `5D70138DF296451519E6B6BA85535B109086CB25FFB3B3F8024219CC3D4A124D`
- `support/build_task_resolver.py`: `F2B3130E0A83C86EBE43A0A4D054B6F8FCD37A99372C3C8762F953075407D4ED`
- `support/git_engine.py`: `8AAD9185BBD17AF7E712ECD5C0C1D096CDBCB41142ED0BBEC06832DEDA37A2AC`
- `support/project_loader.py`: `FADE3209153A8739C00C4817B79996CA0D6DE1ABD6084704F7F303966AF07588`
- `support/source_finder.py`: `14712164263F6A9EE33365D23B878467D313419FED408F22342381831F2FB23F`

## Organized State, Archive, and Inventory Hashes

- `archive/legacy/qwen35_pre_fix/ai_collaboration_before_qwen35_fix.py`: `BBD67045C21CA1899207F0DBC1025F54BC037950D3AF06FBE1063A1A77E3B31B`
- `archive/legacy/qwen35_pre_fix/openwebui_client_before_qwen35_fix.py`: `1D580744DC4728133D13D8C3E9FA77C85B84A13E88924319BF5320B29969D4DA`
- `runtime/state/last_project.txt`: `C650FD2C65EBF4E26A70C50E43977DF9BA7F215F4D198BDC08FA986670567C18`
- `workspace_logs/organization/inventory/agent_inventory.txt`: `8C31C05183C6A9DF1596005F88CFD1DD98A8ED0FF06CB5BFBE03E7C15406688E`

## Runtime Commands

```bat
python main.py
python -m engines.learning_engine --help
python -m engines.evaluation_engine --help
```

## Parent Folder Cleanup

Parent root: `C:\Users\91939\Documents\Evidence Collection on Agent`

No obsolete parent-level documentation copies existed.

The authoritative documentation remains:

`Agent/documentation/`
