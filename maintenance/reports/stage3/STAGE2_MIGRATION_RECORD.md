# Stage 2（及 Stage 1）既有报告归档迁移记录

> 状态：Stage 3 阶段报告（归档哈希校验记录；归档文件本身保持逐字节不变）
> 证据标记：`VERIFIED`（SHA-256/文件状态实测） / `UNKNOWN`（未验证项）

- 迁移日期：2026-12-25（本地时间）
- 执行阶段：Stage 3（资料整合）
- 目标：将项目既有维护报告统一收束到单一维护资料根目录 `E:\Opencode_project\Wenyi-Personal\maintenance\`
- 基线：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（迁移前工作区干净）

## 1. 迁移原则与范围

- 迁移（复制）来源：
  - Stage 2 正式报告目录：`E:\Opencode_project\reports\stage2_independent_maintenance\`（7 份）
  - Stage 1 报告：`E:\Opencode_project\reports\git-initialization-report.md`（1 份；同属项目维护资料，一并归档，不改变内容）
- 迁移目标：
  - `maintenance/reports/stage2/`
  - `maintenance/reports/stage1/`
- 采用**逐字节复制**，迁移前后使用 SHA-256 校验；**未修改任何历史结论或正文**。
- **外部原文件保留未删除**（`E:\Opencode_project\reports\...` 仍在）；本次未获得删除外部原文件的明确授权。后续是否清理外部副本由维护者决定。
- 未移动任何源码、配置、测试、产品文档、技能文件或运行数据；仓库内 `docs/`、`README.md`、`AGENTS.md`、`CONTRIBUTING.md`、`.agents/`、包内 README、`.github/pull_request_template.md`、测试文档（如 `apps/web/tests/proofreading-performance.md`、`packages/ui/tests/platform-split.md` 等）均为产品源码/工程文档，不属于维护报告，保持原位。
- 全仓库（迁移前）检查：无 `maintenance/`、`reports/`、`audit/` 等既有维护资料目录；Git 工作区干净（`git status --short` 为空）；未发现此前 Agent 遗留的维护报告或临时审计 Markdown。

## 2. 迁移哈希记录（SHA-256）

### 2.1 Stage 2 七份正式报告 → `maintenance/reports/stage2/`

| 文件 | 字节数（源=目标） | SHA-256（迁移前 = 迁移后） | 校验 |
| --- | ---: | --- | --- |
| `architecture-audit.md` | 102,654 | `03498B99E25B8CDC4127D04029F260F6C8D0616DC3D508178951BE363B9A4BCF` | 一致 |
| `EXECUTIVE_SUMMARY.md` | 20,489 | `B8A3CDE6A61F50329827D1CD94C45AE044D738D338BD6BADA35E175E2C139382` | 一致 |
| `github-independence-audit.md` | 29,506 | `15A1F426561ECC8672B160D09AC469D94CDCC2D8CBBA96E9B1447D770C5CD7BE` | 一致 |
| `git-workflow-design.md` | 25,910 | `E7D2B9FBA46E51957929FC50A410EC1B902327774B438508E7AED66DCCB121F3` | 一致 |
| `maintenance-system-design.md` | 45,920 | `707F31DA62A45D39B1471980E308AF708A936BDACEF77E8D934397A7DB07DD44` | 一致 |
| `refactoring-roadmap.md` | 83,109 | `EC403B4CE2308BE9939FC461409361C8F59F5338CE767A54AFBBEB47C2F16BB9` | 一致 |
| `technical-debt-inventory.md` | 43,935 | `AA1E932ED6905D01FA64B15273A83AC26BC8EC0DA3C0D8F35872A7E28E71DFB5` | 一致 |

### 2.2 Stage 1 报告 → `maintenance/reports/stage1/`

| 文件 | 字节数（源=目标） | SHA-256（迁移前 = 迁移后） | 校验 |
| --- | ---: | --- | --- |
| `git-initialization-report.md` | 42,725 | `6DFF642A44441E7F8783912483C0E30EDE817B03B32ACB7CAB989B689AE09063` | 一致 |

## 3. 源/目标路径对应

| 源路径（保留） | 目标路径（归档） |
| --- | --- |
| `E:\Opencode_project\reports\stage2_independent_maintenance\<上述 7 文件>` | `E:\Opencode_project\Wenyi-Personal\maintenance\reports\stage2\<同名>` |
| `E:\Opencode_project\reports\git-initialization-report.md` | `E:\Opencode_project\Wenyi-Personal\maintenance\reports\stage1\git-initialization-report.md` |

## 4. 迁移后验证

- 8 个文件源/目标字节数相同、SHA-256 全部一致（`Get-FileHash -Algorithm SHA256`）。
- 外部原始目录/文件仍存在（未删除）。
- 仓库工作区在复制后仅出现未跟踪目录 `maintenance/`；未暂存、未提交（遵守 Stage 3 禁止 `git add`/`commit`/`push`）。
- 说明：Stage 2 报告内的相对链接/路径是按其原始撰写语境记录的；归档后**正文未改写**，本记录与 `maintenance/README.md`、`maintenance/reports/stage3/DOCUMENTATION_INDEX.md` 提供新的导航和路径解释。
