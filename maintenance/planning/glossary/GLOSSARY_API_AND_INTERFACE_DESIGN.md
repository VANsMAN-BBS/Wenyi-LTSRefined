# 术语表 API 与接口设计（GLOSSARY_API_AND_INTERFACE_DESIGN）

> 状态：Stage 4 术语表专项接口设计（静态源码调查/架构设计；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；设计/迁移决策均为 `PROPOSED`（未获批准）

## 1. 接口分层与原则

1. **领域服务 → 端口（Protocol）→ 适配器**：`wenyi_core` 新增术语域子包（建议 `wenyi_core/glossary_domain/`，内分 `models.py`、`ports.py`、`services.py`、`render.py`），只依赖 DTO 与端口；SQLite/PG/HTTP 适配器在平台层装配。`PROPOSED`
2. **读写分离契约**：写端口（`GlossaryRepository`、`GlossaryLinkRepository`、`GlossarySnapshotStore`）以聚合为单位、带 `expected_revision`、每方法一个事务；读端口（`GlossaryQueryPort`）只接受 `snapshot_id`（或只读投影），永不暴露可变行对象。`PROPOSED`
3. **消费方只认快照**：翻译、标题、Review、Precision、Autofix 只通过 `GlossaryPinStore` 取 pin、通过 `GlossaryQueryPort` 读快照与 `GlossaryPromptAdapter` 渲染；不导入 SQLite/PG，不直接调用 `GlossaryStore`。`PROPOSED`
4. **兼容门面**：现有 `Storage` 协议的术语方法（`storage/protocol.py:86-98`，`VERIFIED`）保留签名并委托到新端口；legacy 路由与 CLI 命令在过渡期继续可用。
5. **可传输**：所有端口方法参数/返回值是可序列化 DTO（dataclass + 基本类型），便于将来可选独立服务（方案 C）只替换适配器。

## 2. 领域 DTO（`PROPOSED`）

```python
# wenyi_core/glossary_domain/models.py（伪代码；仅接口提案，未落地）
# 约定：以下记录类型均为不可变 dataclass（@dataclass(frozen=True)，为省行省略装饰器）；时间为 UTC ISO-8601 字符串。
from dataclasses import field; from typing import Literal, Mapping  # field 仅用于 default_factory

LibraryStatus = Literal["active", "archived", "deleted"]
TermStatus = Literal["ok", "candidate", "conflict", "deprecated", "merged"]
SenseStatus = Literal["ok", "candidate", "conflict", "deprecated"]
SnapshotKind = Literal["library_release", "project_view"]
PinPolicy = Literal["follow", "pinned"]
OverrideAction = Literal["replace", "suppress", "add"]
ConflictStatus = Literal["open", "resolved", "dismissed", "superseded"]
ConflictResolutionKind = Literal["keep_existing", "accept_proposed", "custom", "defer"]
class Provenance:
    kind: Literal["manual", "model_extract", "import", "legacy_migration", "note_model", "system"]
    ref: str = ""; project_id: str | None = None; chapter: int | None = None  # provenance only; never an FK
class SenseRecord:
    sense_id: str; term_id: str; sense_key: str; target: str; context_note: str = ""
    status: SenseStatus = "ok"; confidence: float | None = None; is_default: bool = False; position: int = 0
    provenance: Provenance = Provenance("manual"); created_at: str = ""; updated_at: str = ""
class AliasRecord:
    alias_id: str; term_id: str; alias: str; alias_key: str; origin: str = "manual"; created_at: str = ""
class NoteFactRecord:
    fact_id: str; term_id: str; sense_id: str | None; text: str; refs: tuple[str, ...]
    when: tuple[str, ...] = (); corrects_fact_id: str | None = None; reason: str | None = None
    origin: Literal["editor", "model", "legacy"] = "editor"
    status: Literal["active", "superseded", "rejected"] = "active"
    evidence_digest: str = ""; created_at: str = ""; created_by: str = ""
class TermRecord:
    term_id: str; library_id: str; source: str; source_key: str; reading: str = ""; type: str = "term"
    gender: str = ""; status: TermStatus = "candidate"; confidence: float | None = None
    provenance: Provenance = Provenance("manual"); first_seen_project_id: str | None = None
    first_seen_chapter: int | None = None; position: int = 0; created_at: str = ""; updated_at: str = ""
    deleted_at: str | None = None; merged_into_term_id: str | None = None
    senses: tuple[SenseRecord, ...] = (); aliases: tuple[AliasRecord, ...] = ()
    facts: tuple[NoteFactRecord, ...] = (); editor_note: str = ""
class LibraryRecord:
    library_id: str; name: str; description: str = ""; source_lang: str = "auto"; target_lang: str = ""
    status: LibraryStatus = "active"; revision: int = 1; origin: Provenance = Provenance("manual")
    created_at: str = ""; updated_at: str = ""; archived_at: str | None = None; deleted_at: str | None = None
class SnapshotHeader:
    snapshot_id: str; kind: SnapshotKind; digest: str; library_id: str | None = None
    library_revision: int | None = None; project_id: str | None = None; label: str = ""
    source_lang: str = "auto"; target_lang: str = ""; term_count: int = 0
    provenance: Mapping[str, object] = field(default_factory=dict); created_at: str = ""; created_by: str = ""
class SnapshotTerm:
    position: int; term_id: str; library_id: str; sense_id: str | None; source: str; source_key: str
    target: str; reading: str = ""; type: str = "term"; gender: str = ""; aliases: tuple[str, ...] = ()
    note_guidance: str = ""; note_facts: tuple[Mapping[str, object], ...] = ()
    status: TermStatus = "ok"; confidence: float | None = None
    provenance: Mapping[str, object] = field(default_factory=dict)
    origin: Literal["library", "override", "project_add"] = "library"; priority: int = 0
class ProjectLink:
    project_id: str; library_id: str; priority: int = 100; enabled: bool = True
    pin_policy: PinPolicy = "follow"; pinned_snapshot_id: str | None = None
    merge_policy: str = "priority"; created_at: str = ""; updated_at: str = ""
class ProjectOverride:
    override_id: str; project_id: str; library_id: str | None; source_key: str; source: str
    action: OverrideAction; sense_key: str = ""; target: str = ""; reading: str = ""; type: str = "term"
    aliases: tuple[str, ...] = (); note: str = ""; created_at: str = ""; updated_at: str = ""
class ConflictRecord:
    conflict_id: str; kind: Literal["library_candidate", "cross_library", "project_override", "note"]
    library_id: str | None; project_id: str | None; source_key: str; term_id: str | None; sense_id: str | None
    existing_target: str | None; proposed_target: str | None
    existing_ref: Mapping[str, object]; proposed_ref: Mapping[str, object]; chapter: int | None = None
    evidence_digest: str = ""; status: ConflictStatus = "open"; resolution: ConflictResolutionKind | None = None
    resolved_target: str | None = None; resolved_by: str | None = None; resolved_at: str | None = None
    resolution_note: str = ""; created_at: str = ""
class CandidateProposal:
    source: str; target: str; reading: str = ""; type: str = "term"; gender: str = ""
    aliases: tuple[str, ...] = (); note_facts: tuple[Mapping[str, object], ...] = ()
    provenance: Provenance = Provenance("model_extract"); confidence: float | None = None
    request_id: str = ""; chapter: int | None = None
class TaskPin:
    task_id: str; project_id: str; snapshot_id: str; digest: str; pinned_at: str
    pin_policy: PinPolicy; renderer_version: str; inputs_digest: str
class Page:
    items: tuple[object, ...]; next_cursor: str | None = None; total: int | None = None
```

**错误模型**

```python
class GlossaryError(Exception):
    code: str = "glossary_error"; http_status: int = 400; cli_exit: int = 2

class GlossaryNotFound(GlossaryError): code = "glossary_not_found"; http_status = 404
class GlossaryValidationError(GlossaryError): code = "glossary_invalid"; http_status = 422
class GlossaryVersionConflict(GlossaryError): code = "glossary_version_conflict"; http_status = 409
class GlossaryLinkExistsError(GlossaryError): code = "glossary_link_exists"; http_status = 409
class GlossaryDuplicateSource(GlossaryError): code = "glossary_duplicate_source"; http_status = 409
class GlossarySnapshotMissing(GlossaryError): code = "glossary_snapshot_missing"; http_status = 409
class GlossaryReadOnlyError(GlossaryError): code = "glossary_read_only"; http_status = 409
class GlossaryImportTooLarge(GlossaryError): code = "glossary_import_too_large"; http_status = 413
```

## 3. 端口（Ports）

```python
from typing import Protocol, Sequence

class GlossaryRepository(Protocol):
    """Catalog 写侧 + 管理读；每个写方法 = 一个事务，成功即推进 library.revision 并写审计。"""
    # 库管理
    def create_library(self, *, name: str, source_lang: str = "auto", target_lang: str = "", description: str = "",
                       origin: Provenance = Provenance("manual"), actor: str = "user", request_id: str) -> LibraryRecord: ...
    def update_library(self, library_id: str, patch: Mapping[str, object], *, expected_revision: int, actor: str) -> LibraryRecord: ...
    def archive_library(self, library_id: str, *, expected_revision: int, actor: str) -> LibraryRecord: ...
    def restore_library(self, library_id: str, *, expected_revision: int, actor: str) -> LibraryRecord: ...
    def delete_library(self, library_id: str, *, expected_revision: int, force: bool = False, actor: str) -> LibraryRecord: ...
    # 术语/义项/别名/笔记
    def create_term(self, library_id: str, draft: Mapping[str, object], *, expected_revision: int, actor: str, request_id: str) -> TermRecord: ...
    def update_term(self, term_id: str, patch: Mapping[str, object], *, expected_revision: int, actor: str) -> TermRecord: ...
    def delete_term(self, term_id: str, *, expected_revision: int, actor: str) -> TermRecord: ...
    def merge_terms(self, source_term_id: str, target_term_id: str, *, expected_revision: int, actor: str) -> TermRecord: ...
    def split_term(self, term_id: str, plan: Mapping[str, object], *, expected_revision: int, actor: str) -> tuple[TermRecord, ...]: ...
    def propose_candidate(self, library_id: str, proposal: CandidateProposal) -> Mapping[str, object]:
        """唯一候选写入口；返回 {outcome, changed, term_id?, conflict_id?}，outcome ∈ accepted|unchanged|conflict|conflict_existing。"""
        ...
    # 冲突（原子解决）
    def get_conflict(self, conflict_id: str) -> ConflictRecord | None: ...
    def list_conflicts(self, *, library_id: str | None = None, project_id: str | None = None, status: ConflictStatus = "open",
                       cursor: str | None = None, limit: int = 50) -> Page: ...
    def resolve_conflict(self, conflict_id: str, *, decision: str, target: str | None = None, note: str = "",
                         close_related: bool = False, expected_revision: int | None = None, actor: str = "user",
                         request_id: str = "") -> Mapping[str, object]: ...
    # 管理读
    def get_library(self, library_id: str) -> LibraryRecord | None: ...
    def list_libraries(self, *, status: LibraryStatus | None = "active", query: str = "", cursor: str | None = None, limit: int = 50) -> Page: ...
    def get_term(self, term_id: str) -> TermRecord | None: ...
    def list_terms(self, library_id: str, *, query: str = "", term_type: str = "", status: TermStatus | None = None,
                   cursor: str | None = None, limit: int = 50) -> Page: ...
    def list_audit(self, library_id: str, *, from_revision: int = 0, cursor: str | None = None, limit: int = 100) -> Page: ...

class GlossaryLinkRepository(Protocol):
    """项目↔库关联与项目覆盖；不推进库 revision，但写审计与项目视图失效标记。"""
    def attach(self, *, project_id: str, library_id: str, priority: int = 100, enabled: bool = True,
               pin_policy: PinPolicy = "follow", pinned_snapshot_id: str | None = None, actor: str = "user", request_id: str) -> ProjectLink: ...
    def update_link(self, *, project_id: str, library_id: str, patch: Mapping[str, object], expected_updated_at: str, actor: str = "user") -> ProjectLink: ...
    def detach(self, *, project_id: str, library_id: str, remove_overrides: bool = True, request_id: str = "") -> bool: ...
    def detach_all(self, *, project_id: str) -> int: ...   # 项目删除时调用；幂等
    def list_links(self, *, project_id: str | None = None, library_id: str | None = None, enabled_only: bool = False) -> list[ProjectLink]: ...
    def set_override(self, *, project_id: str, library_id: str | None, source_key: str, source: str, action: OverrideAction,
                     sense_key: str = "", target: str = "", reading: str = "", type: str = "term", aliases: Sequence[str] = (),
                     note: str = "", expected_updated_at: str | None = None, actor: str = "user") -> ProjectOverride: ...
    def remove_override(self, *, project_id: str, override_id: str, actor: str = "user") -> bool: ...
    def list_overrides(self, *, project_id: str, library_id: str | None = None) -> list[ProjectOverride]: ...

class GlossarySnapshotStore(Protocol):
    """不可变快照；release 由库 revision 生成，project_view 由 LinkService 请求生成。"""
    def create_release(self, *, library_id: str, label: str = "", expected_revision: int | None = None, actor: str = "user") -> SnapshotHeader: ...
    def get_header(self, snapshot_id: str) -> SnapshotHeader | None: ...
    def get_terms(self, snapshot_id: str) -> tuple[SnapshotTerm, ...]: ...
    def get_conflicts(self, snapshot_id: str) -> tuple[Mapping[str, object], ...]: ...
    def list_releases(self, library_id: str, *, cursor: str | None = None, limit: int = 20) -> Page: ...
    def find_project_view(self, project_id: str, inputs_digest: str) -> SnapshotHeader | None: ...
    def save_project_view(self, header: SnapshotHeader, terms: Sequence[SnapshotTerm], conflicts: Sequence[Mapping[str, object]]) -> SnapshotHeader: ...
    def delete_unreferenced_views(self, *, project_id: str, keep_ids: Sequence[str], max_keep: int) -> int: ...

class GlossaryPinStore(Protocol):
    """项目侧 task pin（ArtifactStorage 适配）；与 catalog 快照分离。"""
    def get_pin(self, project_id: str, task_id: str) -> TaskPin | None: ...
    def save_pin(self, pin: TaskPin) -> None: ...
    def list_pin_snapshot_ids(self, project_id: str) -> set[str]: ...
    def delete_pin(self, project_id: str, task_id: str) -> bool: ...

class GlossaryQueryPort(Protocol):
    """只读、只认快照；实现可安全缓存与跨线程共享。"""
    def get_header(self, snapshot_id: str) -> SnapshotHeader: ...       # 缺失 -> GlossarySnapshotMissing
    def get_terms(self, snapshot_id: str) -> tuple[SnapshotTerm, ...]: ...
    def get_terms_by_snapshot_key(self, snapshot_id: str, source_key: str) -> SnapshotTerm | None: ...
    def match_text(self, snapshot_id: str, text: str) -> tuple[SnapshotTerm, ...]: ...
    def match_many(self, snapshot_id: str, texts: Sequence[str]) -> tuple[tuple[SnapshotTerm, ...], ...]: ...
    def recurring_terms(self, snapshot_id: str, text: str, *, min_occurrences: int = 2) -> tuple[SnapshotTerm, ...]: ...
    def get_terms_for_source(self, snapshot_id: str, sources: Sequence[str]) -> tuple[SnapshotTerm, ...]: ...

class GlossaryPromptAdapter(Protocol):
    """把快照行渲染为提示文本；legacy-1 必须与基线渲染逐字节一致。"""
    renderer_version: str
    def render_mappings(self, header: SnapshotHeader, terms: Sequence[SnapshotTerm], *, source_lang: str, genre: str = "default") -> str: ...
    def render_notes(self, header: SnapshotHeader, terms: Sequence[SnapshotTerm], note_source: str, *, source_lang: str,
                     genre: str = "default", budget: int = 4096) -> str: ...

class GlossaryImportExportPort(Protocol):
    def create_import(self, *, library_id: str | None, format: Literal["json", "csv"], payload: bytes,
                      mode: Literal["merge", "replace", "create_library"], dry_run: bool = False,
                      actor: str = "user", request_id: str) -> Mapping[str, object]: ...
    def get_import(self, job_id: str) -> Mapping[str, object] | None: ...
    def export_library(self, library_id: str, *, format: Literal["json", "csv", "apkg"], snapshot_id: str | None = None) -> bytes: ...
```

**端口的边界与语义要点**

- `GlossaryRepository` 的 `propose_candidate` 是抽取/笔记通道唯一写入口：新 `source_key` → 创建 `status='ok'`（人工/旧行为）或按策略 `candidate`；同 target → 合并元数据并返回 `unchanged`（明确告知是否真的写入：返回值含 `changed: bool`）；不同 target → 开 `library_candidate` 冲突并置 term `status='conflict'`；已存在相同 open 冲突 → 返回 `conflict_existing`，不重复插入。`PROPOSED`
- `resolve_conflict` 语义见 §5.3（`decision='defer'` 仅记录 `resolution_note` 并保持 open，不推进 revision）；`GlossarySnapshotStore.save_project_view` 只由应用服务调用（合并算法在服务层/纯函数，适配器只持久化），`find_project_view` 以 `inputs_digest` 幂等。`PROPOSED`
- 所有列表接口使用不透明游标分页（`cursor` 为 base64 的排序键；`limit` 上限：术语/冲突 200、库 100、审计 500）；`total` 仅在管理列表按需计算（成本高时可为 `None`，需基准）。`PROPOSED`

## 4. 应用服务契约

| 服务 | 方法（语义） | 事务/并发 | 缓存/失效 | 标记 |
| --- | --- | --- | --- | --- |
| `GlossaryLibraryService` | `create/update/archive/restore/delete_library`；`create/update/delete/merge/split_term`；`add_fact/supersede_fact`（经 `update_term`）；`propose_candidate` | 单 catalog 事务；`expected_revision` 必填（`propose_candidate` 除外，可内部重试） | 写后失效该库的 `preview` 缓存；不触碰任何 pin/快照 | `PROPOSED` |
| `GlossaryLinkService` | `attach_library(project_id, library_id, priority, pin_policy, ...)` → `AttachResult{link, view_snapshot: SnapshotHeader, warnings, conflicts_opened}`；`detach_library`；`update_link`；`set_override`；`remove_override`；`detach_all(project_id)` | 单事务写 link/override/审计；随后调用 `GlossarySnapshotService.ensure_project_view` 生成或复用视图快照（可 `defer_snapshot`） | 失效 `preview:<project_id>:*`；旧 `project_view` 快照保留 | `PROPOSED` |
| `GlossarySnapshotService` | `create_release(library_id)`；`ensure_project_view(project_id, *, options)`（计算 `inputs_digest` → 复用/构建）；`pin_for_task(project_id, task_id, *, renderer_version)`；`repin(task_id, ...)`；`prune_snapshots(project_id)` | 快照插入单事务；构建只读已提交库 revision；`pin_for_task` 顺序：确保快照 → 写 pin | 快照不可变，无失效 | `PROPOSED` |
| `GlossaryQueryService` | 实现 `GlossaryQueryPort`；匹配复用现有纯函数（`store.py:84-244, 463-476`）；提供 `to_glossary_terms(terms) -> list[GlossaryTerm]` 兼容映射 | 无写；可并发 | 进程内缓存键见 §7 | `PROPOSED` |
| `GlossaryConflictService` | `list_open(project_id/library_id)`；`resolve(conflict_id, decision, target, note, close_related, expected_revision)`；`propose_candidate` 委托 `LibraryService` | 单事务：更新实体 + 审计 + revision + 关闭目标冲突 | 失效库 `preview` 与相关项目 `preview` | `PROPOSED` |
| `GlossaryImportExportService` | `start_import(...)`（创建 job、分块/事务应用、生成报告）；`export_library`；`export_project_view(project_id, format)`（兼容旧路由） | job 幂等（`input_digest`+`request_id`）；每批事务；`dry_run` 不写库 | 导入成功后失效该库 `preview` | `PROPOSED` |
| `GlossaryMigrationService` | 仅在迁移工具中使用（见迁移计划）；不进入常规请求路径 | 离线/维护窗口 | — | `PROPOSED` |

**消费方接入（伪代码，非现有代码）**

```python
# 任务启动（翻译 / 标题 / Review / Precision 通用）
pin = pins.get_pin(project_id, task_id)
if pin is None:
    header = snapshots.ensure_project_view(project_id, options=default_options(project_id))
    pin = TaskPin(task_id, project_id, header.snapshot_id, header.digest, now_utc(), resolved_policy,
                  "legacy-1", header.provenance["inputs_digest"])
    pins.save_pin(pin)
terms = query.get_terms(pin.snapshot_id)                    # tuple[SnapshotTerm, ...] 不可变
glossary_text = prompts.render_mappings(header, terms, source_lang=project.source_lang)
# 抽取候选（取代直接 store.upsert_term）
result = library_service.propose_candidate(library_id, CandidateProposal(
    t.source, t.target, t.reading, t.type, t.gender, tuple(t.aliases),
    provenance=Provenance("model_extract", project_id=project_id, chapter=chapter),
    request_id=batch_request_id, chapter=chapter))
# result.outcome ∈ {"accepted","unchanged","conflict","conflict_existing"}；冲突进入统一冲突队列
```

## 5. 关键流程时序（Mermaid）

### 5.1 attach library

```mermaid
sequenceDiagram
    actor U as 用户 (UI/CLI)
    participant L as GlossaryLinkService
    participant R as GlossaryRepository/LinkRepository
    participant S as GlossarySnapshotService
    participant SS as GlossarySnapshotStore
    U->>L: attach_library(project_id, library_id, priority, pin_policy, request_id)
    L->>R: 校验库 active/未删 + 事务: 插入 link + 审计 link.attached -> ProjectLink
    L->>S: ensure_project_view(project_id)
    S->>SS: find_project_view(project_id, inputs_digest)
    alt 已有相同 inputs_digest 的快照
        SS-->>S: SnapshotHeader (复用)
    else 需要构建
        S->>R: 读启用 links / 库 revision 行 / overrides
        S->>SS: save_project_view(合并、冲突记录、排序、digest) 单事务 -> SnapshotHeader
    end
    S-->>L: SnapshotHeader(view_snapshot)
    L-->>U: AttachResult{link, view_snapshot, warnings, conflicts_opened}
    Note over U,S: 旧运行任务继续使用自己的 pin；不重算、不中断
```

### 5.2 任务启动时读取固定快照

```mermaid
sequenceDiagram
    participant T as 任务调度/Translation/Review
    participant P as GlossaryPinStore (项目工件)
    participant S as GlossarySnapshotService
    participant SS as GlossarySnapshotStore
    participant Q as GlossaryQueryService
    participant A as GlossaryPromptAdapter
    T->>P: get_pin(project_id, task_id)
    alt 已有 pin (续跑/重试)
        P-->>T: TaskPin(snapshot_id, digest, renderer_version)
    else 首次启动
        T->>S: ensure_project_view(project_id, options)
        S->>SS: find_project_view(inputs_digest)
        alt 未命中
            S->>SS: 读 links/库已提交 revision/overrides -> save_project_view(...) -> SnapshotHeader
        end
        S-->>T: SnapshotHeader
        T->>P: save_pin(TaskPin{task_id, snapshot_id, digest, renderer_version})
    end
    T->>Q: get_header(snapshot_id) 校验 digest 存在
    Q->>SS: load snapshot rows
    Q-->>T: header + terms (immutable)
    T->>A: render_mappings / render_notes (renderer_version)
    A-->>T: prompt text (legacy-1 字节兼容)
    Note over T,SS: 运行期间库被编辑 -> 新 revision/快照；本任务始终读旧 snapshot_id
```

### 5.3 冲突解决（单事务）

```mermaid
sequenceDiagram
    actor U as 用户 (UI/CLI)
    participant C as GlossaryConflictService
    participant R as GlossaryRepository (catalog tx + audit)
    U->>C: resolve_conflict(conflict_id, decision, target?, note, close_related, expected_revision)
    C->>R: BEGIN IMMEDIATE (SQLite) / 事务 (PG)
    R->>R: 读冲突(status=open) + 当前 term/sense
    alt decision = keep_existing
        R->>R: 保持 target；无其他 open 冲突则 term.status conflict->ok
    else accept_proposed / custom
        R->>R: 更新默认 sense.target 或新增/调整 sense；重算 is_default；term.status 同上
    else defer
        R-->>C: 仅追加 resolution_note，保持 open（不推进 revision）
    end
    R->>R: 仅关闭本次冲突(status=resolved)；close_related=true 才关闭同源其余 open 冲突
    R->>R: 写审计 conflict.resolved{before, after, resolution, target}；revision += 1（校验 expected_revision）
    R-->>C: COMMIT -> ConflictRecord + 新 revision
    C-->>U: {conflict, revision, opened_snapshot_needed: true}
    Note over U,R: 新任务启动时重建 project_view；运行中任务旧 pin 不变
```

## 6. HTTP API 草案（Web/Desktop 共享 `wenyi_backend`）

**库级（前缀 `/glossary`）**

| 方法与路径 | 用途 | 并发/返回 | 标记 |
| --- | --- | --- | --- |
| `GET /glossary/libraries?status=&query=&cursor=&limit=` | 列出库 | `Page[LibraryOut]` | `PROPOSED` |
| `POST /glossary/libraries` | 创建库 | 201 `LibraryOut`；`request_id` 幂等 | `PROPOSED` |
| `GET/PATCH /glossary/libraries/{lid}` | 详情/更新 | `PATCH` 需 `expected_revision`，不匹配 409 `glossary_version_conflict` + 当前 `revision` | `PROPOSED` |
| `POST /glossary/libraries/{lid}/archive`、`/restore` | 归档/恢复 | 需 `expected_revision` | `PROPOSED` |
| `DELETE /glossary/libraries/{lid}?force=false` | 删除（有 link 且未 force → 409 `glossary_link_exists` + 关联项目列表） | `expected_revision` 查询参数或 `If-Match` | `PROPOSED` |
| `GET/POST /glossary/libraries/{lid}/terms` | 列表/新增 | 列表 `cursor/limit`；新增 `expected_revision` | `PROPOSED` |
| `GET/PATCH/DELETE /glossary/libraries/{lid}/terms/{tid}` | 详情/编辑/软删 | `PATCH`/`DELETE` 需 `expected_revision` | `PROPOSED` |
| `POST /glossary/libraries/{lid}/terms/{tid}/merge`、`/split` | 合并/拆分 | 需 `expected_revision`；返回受影响术语 | `PROPOSED` |
| `POST /glossary/libraries/{lid}/terms/lookup` | 批量按 source 精确查（≤500） | 兼容现有 `TermLookup` 上限（`schemas.py` `TermLookup max_length=500`，`VERIFIED`） | `PROPOSED` |
| `POST /glossary/libraries/{lid}/candidates` | 提交候选（内部/工具可用） | `CandidateProposal`；幂等 `request_id` | `PROPOSED` |
| `GET /glossary/conflicts?library_id=&project_id=&status=open&cursor=&limit=` | 冲突列表 | `Page[ConflictOut]`（字段全量，PG 不再缺列） | `PROPOSED` |
| `POST /glossary/conflicts/{cid}/resolve` | 原子解决 | 返回 `ConflictOut` + `revision`；废弃旧的“按 cid 关闭同源全部”行为，改由 `close_related` 显式控制 | `PROPOSED` |
| `POST /glossary/libraries/{lid}/releases`、`GET .../releases` | 发布库快照/列出 | `create_release` 同 revision 幂等 | `PROPOSED` |
| `GET /glossary/snapshots/{sid}`、`/terms`、`/render-preview` | 快照头/行/渲染预览（只读） | `render-preview` 返回文本与 `renderer_version` | `PROPOSED` |
| `POST /glossary/libraries/{lid}/imports`、`GET /glossary/imports/{job_id}` | 导入任务（JSON/CSV，≤5 MiB，dry-run） | 413 `glossary_import_too_large`；返回 job + 报告 | `PROPOSED` |
| `GET /glossary/libraries/{lid}/export?format=json|csv|apkg` | 库级导出 | 二进制/文本下载 | `PROPOSED` |

**项目关联（前缀 `/projects/{pid}`）**

| 方法与路径 | 用途 | 说明 | 标记 |
| --- | --- | --- | --- |
| `GET /projects/{pid}/glossary-links` | 项目关联的库（按优先级） | 含 `priority/enabled/pin_policy/pinned_snapshot_id` | `PROPOSED` |
| `PUT /projects/{pid}/glossary-links/{lid}` | attach 或更新（body: priority, enabled, pin_policy, pinned_snapshot_id, request_id） | 返回 `AttachResult`（含 `view_snapshot_id, digest, warnings, conflicts_opened`） | `PROPOSED` |
| `DELETE /projects/{pid}/glossary-links/{lid}?remove_overrides=true` | detach | 不删除库/快照 | `PROPOSED` |
| `GET /projects/{pid}/glossary-overrides`、`PUT/DELETE .../{override_id}` | 项目覆盖管理 | `replace/suppress/add`；`set_override` 幂等 | `PROPOSED` |
| `GET /projects/{pid}/glossary-view` | 当前项目视图（即时预览：每行含来源库/覆盖/优先级/冲突） | 不落快照或写 `preview` 缓存 | `PROPOSED` |
| `POST /projects/{pid}/glossary-view/snapshots` | 显式物化项目视图快照 | 返回 `SnapshotHeader` | `PROPOSED` |

**兼容路由（保留，语义按 feature flag 分派）**：`/projects/{pid}/glossary/terms*`、`/conflicts*`、`/export`、`/import` 保持现有 URL 与响应 schema（`routers/glossary.py:71-270`，`VERIFIED`）；`library` 模式下：`GET terms/page` 从当前项目视图投影并映射为 `TermOut`；`PUT terms/{source}` 写项目 `override(replace)`（或对项目本地 `add` 词直接更新）；`DELETE` 写 `override(suppress)`；`POST terms` 写 `override(add)`；`POST conflicts/{cid}/resolve` 委托 `GlossaryConflictService.resolve`（`close_related=false`）；`POST import` 在项目上下文中导入为 override/add 或（显式 `target_library_id` 时）库级导入任务；`GET export` 从项目视图快照导出。`PROPOSED`

## 7. 缓存键与失效

| 缓存 | 键 | 值 | 失效/说明 | 标记 |
| --- | --- | --- | --- | --- |
| 快照缓存 | `("snap", snapshot_id, digest)` | `tuple[SnapshotTerm, ...]` + header | 快照不可变，永不失效；进程内 LRU 或按任务生命周期持有 | `PROPOSED` |
| 匹配器缓存 | `("match", snapshot_id, digest, matcher_version)` | 规范化语料/索引 | 随 `snapshot_id` 更换自然淘汰；`matcher_version` 对应 `_match_text`/`GlossaryOccurrenceMatcher` 语义版本 | `PROPOSED` |
| 映射渲染 | `("render.mappings", snapshot_id, digest, renderer_version, source_lang, genre)` | 提示文本 | 纯函数结果 | `PROPOSED` |
| 笔记渲染 | `("render.notes", snapshot_id, digest, renderer_version, source_lang, genre, sha256(note_source))` | 笔记块文本 | 依赖批次文本，按批变化；与映射块分开以保留前缀缓存 | `PROPOSED` |
| 项目视图复用 | `inputs_digest = sha256(canonical(links, library revisions/releases, overrides, options))` | 已有 `project_view` 快照 | link/override/库写后 `inputs_digest` 改变 → 自动重建；旧快照不变 | `PROPOSED` |
| 项目视图预览 | `("preview", project_id, inputs_digest)` | 合并结果（未持久化快照） | 写 link/override/库时按 `inputs_digest` 自然失效 | `PROPOSED` |
| Review 指纹（兼容） | 对快照行按 legacy 顺序转 `GlossaryTerm` 后用现有算法（`review_workflow.py:97-100`） | 旧会话可复用的指纹 | 与 `snapshot.digest` 双记录；legacy-1 渲染下两者等价性由测试保证 | `PROPOSED` |

## 8. CLI 命令面（`wenyi glossary ...`）

```text
wenyi glossary library list|show [<library-id>] [--status active|archived|all] [--json]
wenyi glossary library create <name> [--source-lang ja --target-lang zh] [--description ...]
wenyi glossary library archive|restore|delete <library-id> [--force] [--expected-revision N]
wenyi glossary term list --library <id> [--query Q] [--type T] [--status S] [--cursor C] [--limit N]
wenyi glossary term add|edit|delete --library <id> [--term <term-id>] --source S [--target T] [--reading R] [--alias A ...] [--expected-revision N]
wenyi glossary term merge --library <id> <source-term-id> <target-term-id> --expected-revision N
wenyi glossary conflicts [--library <id>] [--input <source>] [--json]
wenyi glossary resolve <conflict-id> --decision keep_existing|accept_proposed|custom|defer [--target T] [--close-related]
wenyi glossary release create --library <id> [--label L]
wenyi glossary import <file.json|csv> --library <id> [--mode merge|replace] [--dry-run] | --create-library <name>
wenyi glossary export --library <id> --format json|csv|apkg -o <output>
wenyi glossary link|unlink <library-id> --input <source> [--priority N] [--pin-policy follow|pinned --pinned-snapshot <sid>]
wenyi glossary links --input <source>  # 列出项目关联；override 子命令见下
wenyi glossary override set|remove --input <source> [--library <id> --source <s> --action replace|suppress|add --target T | --override-id <id>]
wenyi glossary snapshot show <snapshot-id>|--task <task-id> --input <source>
```

- 兼容旧命令：`wenyi glossary list|conflicts|resolve <input> ...` 保留（`cli/commands/glossary.py:24-101`，`VERIFIED`）；`list`/`conflicts`/`resolve` 在 `library` 模式下按“输入项目当前视图/pin”解析，并提示新命令。`--input <source>` 沿用现有运行目录解析（`runstore_for_cli`）。全局 `--glossary-catalog <path>` 覆盖默认 catalog 位置。`PROPOSED`

## 9. 事件与可观测性

| 事件名 | 触发 | 关键字段（不含量词全文/凭据） | 标记 |
| --- | --- | --- | --- |
| `glossary.library.created/updated/archived/restored/deleted` | 库生命周期 | `library_id, revision, actor, request_id` | `PROPOSED` |
| `glossary.term.created/updated/deleted/merged/split` | 术语变更 | `library_id, term_id, revision, action, actor` | `PROPOSED` |
| `glossary.candidate.accepted/unchanged/conflict_opened/deferred` | 候选准入 | `library_id, source_hash, outcome, conflict_id, project_id, chapter`（`source_hash` 为 source 的截断哈希，避免日志泄露长文本） | `PROPOSED` |
| `glossary.conflict.opened/resolved/dismissed/deferred` | 冲突 | `conflict_id, kind, library_id?, project_id?, resolution, revision` | `PROPOSED` |
| `glossary.release.created`、`glossary.snapshot.created/reused/pruned` | 快照 | `snapshot_id, digest, kind, library_id?, project_id?, inputs_digest` | `PROPOSED` |
| `glossary.link.attached/updated/detached`、`glossary.override.set/removed` | 项目关联 | `project_id, library_id, priority, enabled, pin_policy` | `PROPOSED` |
| `glossary.pin.created/missing/repinned` | 任务 pin | `task_id, project_id, snapshot_id, digest, renderer_version` | `PROPOSED` |
| `glossary.import.started/finished/failed`、`glossary.export.finished` | 导入导出 | `job_id, library_id, format, mode, counts, error_code` | `PROPOSED` |
| `glossary.shadow_divergence`、`glossary.sync_gap`、`glossary.migration.*` | 迁移/影子 | 见迁移计划 §7；指标建议（阈值需基准）：冲突 open 数、解决时长、快照行数与耗时、pin 缺失、影子差异、导入冲突率 | `PROPOSED` |
| 既有事件（过渡期保留）：`glossary_term_added/edited/deleted`、`glossary_conflict_resolved`、`glossary_imported`、`batch_glossary_extracted`、`chapter_glossary_extracted`、`glossary_note_not_adopted`、`glossary_history_alignment_deferred` | 兼容路径 | 原字段不变（`routers/glossary.py:130,144,154,185,243`；`translation.py:481,576`；`glossary_notes.py:121`） | `VERIFIED` |

## 10. 与现有 `Storage` 协议的兼容

| 旧方法（`storage/protocol.py:86-98`） | 目标实现（`legacy` flag） | 目标实现（`library` flag） | 标记 |
| --- | --- | --- | --- |
| `get_term(source)` / `get_terms(sources)` | 原 `GlossaryStore` | 当前 pin 快照（无 pin 时即时预览视图）按 `source_key` 精确查，映射回 `GlossaryTerm` | `PROPOSED` |
| `all_terms()` | 原样（保持插入序；只读快照逻辑不变） | 当前项目视图快照行按 `position` 映射为 `GlossaryTerm`（顺序 = 提示顺序） | `PROPOSED` |
| `list_terms_page(q, term_type, offset, limit)` | 原样 | 基于项目视图投影做同样的 Unicode casefold 子串分页（复用 `search_term_page`，`store.py:100-116`） | `PROPOSED` |
| `upsert_term(term, chapter)` | 原样（抽取/标题/导入） | 委托 `propose_candidate`（返回 `inserted/unchanged/conflict` 兼容字符串；投影到项目“当前库”规则：若项目没有可写库则写项目本地 library，见 ADR） | `PROPOSED` |
| `resolve_term(source, target)` + `mark_conflicts_resolved(source)` | 原样成对语义 | 兼容包装：内部调用 `resolve_conflict`（`close_related` 语义待批）；新代码禁止分开调用 | `PROPOSED` |
| `delete_term(source)` | 原样 | 写 `override(suppress)`（项目视角删除）；删库内术语走 `GlossaryLibraryService.delete_term` | `PROPOSED` |
| `open_conflicts()` / `stats()` | 原样 | 项目视图相关冲突并集 + 视图统计；库级统计走新端口 | `PROPOSED` |
| `update_term(source, term)`（`SqliteStorage`/`adapters`，不在协议内） | 原样 | 统一为 `update_term(term_id, patch, expected_revision)`（库页）或 `set_override(replace)`（项目页）；消除后端分叉 | `PROPOSED` |

**弃用顺序**：新代码只用新端口 → `Storage` 术语方法委托且标 deprecated → 迁移完成后从 `Storage` 协议移除（与规划中的 Storage 端口重构 [MASTER_REFACTORING_PLAN.md](../refactoring/MASTER_REFACTORING_PLAN.md) 对齐）。`PROPOSED`

## 11. 测试契约清单（未来实现时落地；本阶段未运行）

| 层级 | 契约/不变量 | 标记 |
| --- | --- | --- |
| `GlossaryRepository`（SQLite 与 PG 各跑同一套） | 创建库/术语/义项/别名/事实成功并写审计、`revision+1`；`expected_revision` 不匹配抛 `GlossaryVersionConflict`；同 `source_key` 二次创建抛 `GlossaryDuplicateSource`；`propose_candidate` 同 target 幂等、不同 target 开冲突且重复提议不重复插入；`resolve_conflict` 原子（更新 target/状态/冲突/审计/revision，注入提交前失败则全部回滚）；`delete_library` 有 link 未 force 抛 `GlossaryLinkExistsError`；软删后可重建同 `source_key` 新 `term_id`；`merge_terms` 后 `corrects` 引用与 override 重定向一致 | `PROPOSED` |
| `GlossaryLinkRepository` | attach 幂等；detach 不删库/快照；`detach_all` 幂等；override 唯一性（库级 `replace`/`suppress` 与项目级 `add`）；库删除 force 时 link/override 同事务清理并审计 | `PROPOSED` |
| `GlossarySnapshotService/Store` | 同库同 revision 的 release 幂等；同 `inputs_digest` 的 `project_view` 幂等复用；快照行按 `position` 稳定；`digest` golden 向量固定；删除库行后历史快照仍可读；`pin_for_task` 在快照缺失/写 pin 失败后重试不产生不一致 | `PROPOSED` |
| 合并规则（纯函数） | 优先级升序 + `library_id` 决胜；同 target 合并别名（顺序去重）与笔记；不同 target 进入 `snapshot_conflict` 且主行取高优先级；override `replace` 保位置、`suppress` 全来源移除、`add` 末尾追加；确定性：相同输入多次构建同一 `digest` | `PROPOSED` |
| `GlossaryQueryService` | 与现有 `GlossaryStore.terms_in`/`recurring_terms`/`search_term_page` 在随机与边界用例上结果一致（CJK 子串、ASCII/Latin 词边界、`SOURCE_ONLY_TYPES` 仅 source、别名占用规则 `trusted_match_sources`、注音标记剥离、NFKC/casefold）；`match_many` 与逐条 `match_text` 一致；只读并发安全 | `PROPOSED` |
| `GlossaryPromptAdapter`（`legacy-1`） | 对 legacy 单库快照的输出与基线 `render_glossary`/`render_term_notes` 逐字节一致（含 `ja` 读音、`(type, gender)` 标点、双空格别名、4096 笔记预算、省略提示、空库 `(none)`、多行笔记）；`renderer_version` 变化才允许输出变化 | `PROPOSED` |
| `GlossaryPinStore` + 调度 | 首次任务写 pin、续跑读同一 pin；库更新后旧任务结果不变、新任务用新快照；pin 工件损坏/缺失行为明确（缺失则重建；digest 与快照不符抛 `GlossarySnapshotMissing`） | `PROPOSED` |
| `GlossaryImportExportService` | JSON/CSV 往返一致（顺序、别名、笔记可重建）；`dry_run` 不写库；重复提交同 `request_id` 返回同一 job；超 5 MiB 拒绝；冲突行不覆盖；导出内容不含凭据/绝对路径 | `PROPOSED` |
| HTTP 兼容 | 旧路由 URL/响应 schema 不变（`TermOut/TermIn/TermPage/TermLookup/ConflictOut/GlossaryImport`，`schemas.py:196-232, 317-318`）；新错误体 `{code, message, request_id}` 与现有 `ApiError` 风格一致；并发 409 返回当前 `revision`/`updated_at` | `PROPOSED` |
| CLI | 每个命令 `--json` 稳定输出；错误码映射 `cli_exit`；旧 `list/conflicts/resolve` 在两种 flag 下行为符合 §10；`--input` 解析与 `runstore_for_cli` 一致 | `PROPOSED` |
| 事件 | 每次写操作恰好一个领域事件（成功）且字段符合 §9；失败不产生成功事件；事件不包含笔记全文/凭据 | `PROPOSED` |
| 架构边界 | `glossary_domain` 不导入 SQLite/PG/HTTP/FastAPI；`steps/agents` 不导入 catalog 适配器；`wenyi_backend` 不导入平台适配器；运行 `test_architecture_boundaries.py` 与新增端口注入测试 | `PROPOSED` |

## 12. 开放问题

1. `Storage.upsert_term` 在 `library` 模式下投影到哪个库：项目“首个可写库”、每个项目自动拥有的隐式项目本地库，还是只写 override？需 ADR 决策（倾向：项目自动拥有一个 `project-local` 库/或 override `add`，自动抽取默认进入项目本地层，不污染共享库）。`UNKNOWN`
2. `resolve_conflict` 的 `close_related` 默认值（建议 `false`，保持旧路由的“关闭同源全部”需显式开启或保持兼容期 `true`）。`UNKNOWN`
3. 库发布采用显式 `create_release` 还是每次提交自动 release；`follow` 指最新 release 还是最新 revision（见关系文档 §4）。`UNKNOWN` 库级 API 是否放到独立 router 文件（建议新 `routers/glossary_libraries.py`，旧 `routers/glossary.py` 保留兼容）；伪代码中的 `Mapping[str, object]` patch 结构实现时须替换为只允许白名单字段的 `TermPatch`/`LibraryPatch` dataclass。`PROPOSED`

> 关联文档：[GLOSSARY_TARGET_ARCHITECTURE.md](./GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](./GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](./GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN.md](./GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)；规划中的 [TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[MASTER_REFACTORING_PLAN.md](../refactoring/MASTER_REFACTORING_PLAN.md)、[TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY.md](../refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)、[ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[REFACTORING_BATCHES.md](../implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN.md](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY.md](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)；Stage 3 [TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)、[KNOWLEDGE_CONTEXT.md](../../knowledge/translation/KNOWLEDGE_CONTEXT.md)、[BACKEND_COMPONENTS.md](../../knowledge/components/BACKEND_COMPONENTS.md)、[FRONTEND_ARCHITECTURE.md](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md)。
