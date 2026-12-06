# CineStage 第二轮深度源码审计报告

> 审计日期：2026-12-06  
> 审计对象：AVFS `work/mvp15-china-ai-provider-router`，HEAD `8200a670593514c46f4207ba2bf7f39878151427`  
> 对照对象：AVFS `main` 与相关历史分支（本轮代码结论以以上 MVP15 HEAD 为准）  
> 审计方式：通过 GitHub 远程读取源码、测试和路由；未在本地克隆执行测试，未修改 AVFS。  
> 目的：为独立新项目 CineStage 提取可复用设计并识别必须重构的边界。

## 0. 执行摘要

本轮聚焦资产版本、导演/动作控制、生成任务与 Provider 三条主链。结论如下：

1. **AVFS 的全局资产库值得借鉴，但不能直接视为生产级资产不可变存储。** 全局版本以 SQLite 追加记录，项目引用可固定到明确 version_id；然而底层文件复制与项目级 JSON registry 存在非原子写入、并发版本竞争和备份一致性风险。
2. **动作时间轴有可复用的确定性骨架，但语义场景关系求解存在“标记成功而未求解”的问题。** 尤其 facing/reaching_toward 共用根节点 yaw，不能表达“身体保持朝向 A、手伸向 B”。
3. **JobManager 有持久化、attempt history、幂等键、失败重试和恢复机制，但不具备付费任务授权闸门。** AI 视频任务默认 retry_safe=false 是正确方向；但 API 可直接提交任务，且 film assembly 路径也能直接调用视频 Provider。
4. **Provider adapter 的能力描述与模型请求参数有价值，但真实调用的幂等/超时对账仍不完整。** 外部任务已提交、客户端超时或进程崩溃时，必须能恢复 provider_task_id，而不能盲目重新提交。
5. **CineStage 应复用概念与局部算法，不应整体移植 AVFS。** 资产核心、导演意图模型、任务编排器都应重新设计为 CineStage 自己的稳定契约。

总体建议：AVFS 可作为算法与工程参考，不应作为 CineStage 的底层架构模板直接 fork。

---

## 1. 审计范围与证据边界

本轮读取的主要源码：

- `prototype/src/avfs/assets.py`
- `prototype/src/avfs/global_assets.py`
- `prototype/src/avfs/asset_validation.py`
- `prototype/src/avfs/semantic_scene.py`
- `prototype/src/avfs/actions.py`
- `prototype/src/avfs/ik.py`
- `prototype/src/avfs/timeline.py`
- `prototype/src/avfs/film.py`
- `prototype/src/avfs/jobs.py`
- `prototype/src/avfs/job_workers.py`
- `prototype/src/avfs/image_gen.py`
- `prototype/src/avfs/video_gen.py`
- `prototype/src/avfs/server.py`
- 对应的 unified assets、global asset library、job system、semantic scene 测试。

本报告将结论分为：
- **已确认**：从当前读取到的实现可直接确认。
- **风险/缺口**：当前实现缺少相应机制，或语义与代码行为不一致。
- **待验证**：需要本地并发/故障注入/真实 Provider 测试，远程源码审计不能证明运行时结果。

未执行 pytest、未进行并发压力测试、未调用真实付费模型 API。

---

## 2. 资产版本系统

### 2.1 已有能力

#### UnifiedAssetRegistry

`assets.py` 的统一资产记录覆盖角色、角色参考图、服装、发型、配饰、场景、道具、环境、3D 模型、视觉风格、材质、视频、音频和生成输出等类型。

已经实现：
- SHA-256 文件内容摘要；
- 同内容文件去重；
- asset_id + version 的历史版本列表；
- 历史版本查询；
- 资产 ID 路径安全校验；
- 文件落入项目 asset_store；
- 对旧 media_registry 的非破坏兼容读取。

这套“逻辑资产 ID 与物理版本文件分离”的概念值得保留。

#### GlobalAssetLibrary

`global_assets.py` 以 SQLite 保存全局资产、全局版本和项目引用关系：
- `global_assets`：全局资产当前版本指针；
- `global_asset_versions`：版本快照，含 parent_version_id 和 content_hash；
- `project_asset_refs`：项目引用的具体 version_id/version_number；
- `REFERENCE` 与 `FORK` 两种项目绑定模式；
- 全局资产新版本通过追加记录创建；
- 项目可绑定旧版本，不会因为全局资产升级而自动漂移；
- 提供全局资产库 zip 备份/恢复入口。

REFERENCE 模式会限制结构性外观覆盖；FORK 模式允许项目侧 overrides。此设计适合 CineStage 的角色/场景/服装固定化资产库。

### 2.2 已确认的实现缺口

#### A. 项目级 UnifiedAssetRegistry 不是原子事务

`_save_raw()` 使用直接 `write_text()` 覆盖 JSON 索引。登记资产时先复制文件，再写索引。当前实现未见：
- 临时文件 + fsync + atomic replace；
- 写锁或跨进程锁；
- compare-and-swap 版本检查；
- 文件写入与索引提交的事务协调；
- 孤儿文件清理或索引损坏恢复。

**影响：** 并发生成同一个 asset_id 的新版本时，可能发生版本号竞争；进程中断可能留下孤儿文件或损坏索引；多个写入者可能互相覆盖索引变更。

#### B. 全局版本号的并发分配仍有竞态窗口

`create_new_version()` 先查询 latest，再计算 next_num，随后复制文件，最后插入数据库。数据库 UNIQUE(global_asset_id, version_number) 可以阻止重复版本号落库，但无法保证并发调用自动排队重试，也无法保证失败前已复制的文件被回收。

全局版本快照在应用层是 append-only 的，这是优点；但尚不能称为完整的内容寻址、不可变对象存储。数据库表也没有可见的防 UPDATE/DELETE 触发器，因而不可变性依赖应用路径约定和文件权限。

#### C. 文件内容哈希与元数据哈希边界需明确

全局 content_hash 将元数据 payload 与文件 hash 排序后计算。项目级 UnifiedAssetRegistry 则对单个 source_path 计算 SHA-256。两者是不同层次的摘要：
- 单文件摘要：确认某一个文件内容；
- 全局版本摘要：确认资产描述/metadata/tags 与文件摘要集合。

但全局文件列表只保存文件名，摘要列表排序后参与 hash；若一个资产有多个文件，hash 未表达文件名与 hash 的一一对应关系，文件顺序/语义角色也没有进入摘要。应升级为按稳定逻辑键排序的 manifest，例如 `[{slot:"front_ref", sha256:"..."}]`。

#### D. GlobalAssetLibrary 的备份不是全项目一致性快照

`export_backup()` 将 SQLite DB 与全局 files 目录写入 zip；它不包含：
- 各项目的 UnifiedAssetRegistry；
- 项目 Bible/角色服装选择状态；
- 语义场景、关键帧计划和生成任务引用；
- 项目媒体库；
- 生成任务数据库与 Provider 对账状态。

SQLite WAL 模式下，简单复制主 DB 文件还需要确认 checkpoint/一致性策略。当前备份方法未见显式 SQLite backup API 或写入冻结窗口。

restore 会直接覆盖目标 DB 并写入文件；未见完整的 archive manifest 校验、文件 hash 校验、原子切换、恢复前快照或失败回滚。故其是“全局资产库导出/导入”，不能称为整个电影项目的可移植备份。

#### E. REFERENCE/FORK 是引用策略，不是完整的版本化派生资产图

REFERENCE 会绑定明确版本，这是正确的。FORK 的项目侧 overrides 记录在 project_asset_refs 中；从当前读取路径看，它更接近“项目局部覆盖配置”，而不是自动复制完整媒体、生成新 local asset identity、继承关系和可合并差异的完整分叉系统。

需要继续验证 Bible import/export 如何物化这些 overrides；不可将 FORK 名称直接等同于 Git 分支式资产派生。

### 2.3 跨镜头一致性结论

AVFS 的 Bible、Asset Manifest、版本绑定和 GlobalAssetLibrary 为一致性提供了基础，但要实现 CineStage 所需的强一致性，至少还缺少一份**每个镜头冻结的 Asset Snapshot Manifest**：

- character_id + character_version_id；
- face_reference_ids + hashes；
- wardrobe_slot + wardrobe_version_id；
- hair/accessory versions；
- environment_id + environment_version_id；
- prop_id + prop_version_id；
- visual_style_version_id；
- image/video provider 与 model；
- 每个输入图的精确文件 hash；
- prompt template version；
- 导演意图与生成参数版本。

镜头一旦生成，默认必须引用冻结快照。后续升级角色资产只能创建新镜头快照，不能悄悄改变历史镜头输入。

### 2.4 CineStage 决策

**保留概念：**
- Global Asset Library；
- 逻辑 asset_id 与不可变 version_id；
- SHA-256 内容摘要；
- REFERENCE/FORK 思想；
- Asset Manifest；
- Bible readiness / review 状态。

**重做实现：**
- 统一使用 SQLite/PostgreSQL 元数据事务；
- 媒体写入采用临时文件、校验、原子 rename，再提交 manifest；
- 资产版本不可覆盖，已批准版本禁止原位修改；
- 版本号分配使用事务锁/唯一约束 + 冲突重试；
- 内容摘要采用稳定、可排序的多文件 manifest；
- 项目导出采用 manifest + 媒体文件 + DB 快照的完整可移植包；
- 恢复先写临时目录，校验 hash 和引用闭包，通过后原子切换；
- 镜头生成时固化 Asset Snapshot，不依赖“当前最新版本”。

---

## 3. 导演与动作控制系统

### 3.1 已有能力

#### Film Schema

`film.py` 支持：
- actor root transform keyframes；
- action_tracks；
- per-bone pose overrides；
- emotion / emotion_intensity 字段；
- gaze；
- contacts；
- camera 与 shot 信息；
- 动作片段时间范围与 blend_in/blend_out；
- keyframe 时间单调性、动作范围和基础类型校验。

这说明 AVFS 已经从简单的“角色位置动画”发展到动作轨道 + 骨骼姿态 + 交互目标的混合表示。

#### Timeline

`timeline.py` 支持：
- Euler 与 quaternion 转换；
- quaternion SLERP；
- 根节点位置插值；
- 动作片段按时间采样；
- 动作混合；
- 头部/躯干 gaze overlay；
- 双臂 two-bone IK；
- contact clearance；
- foot locking。

这部分可作为 CineStage Animation Stage 的确定性预演层参考。

#### Action Library

`actions.py` 已有 idle、walk、turn、look_at、sit、seated、stand_up、reach、hug、hold_hug、release_hug 等动作概念。它适合用作导演动作词汇与舞台预演，不适合被误认为真实人体表演系统。

### 3.2 核心语义缺陷

#### A. facing 与 reaching_toward 共用根节点旋转

`solve_spatial_relations()` 对 facing 和 reaching_toward 都计算目标方向 yaw，并写入 subject.rotation。

这意味着：
- facing：角色身体朝向目标；
- reaching_toward：角色伸手/伸展朝目标；

两种意图被错误压缩成同一个 root yaw。一个角色即使只需要向侧边伸手，也会被强制转身。

**这是双人互动表达中的结构性错误，不是调 prompt 可以解决的问题。**

#### B. left_of/right_of/next_to/standing_near/holding 只置 verified=True

当前求解器对这些关系没有真正调整对象位置、手部接触、持有状态或几何约束，只把关系标记为 verified。

因此 verified 的语义并不可靠：它可能仅代表“对象存在”，并不代表关系已经被求解或通过几何验证。

CineStage 必须将状态拆为：
- declared：导演声明；
- solved：求解器生成了具体变换/目标；
- validated：几何/语义检查通过；
- rejected：约束冲突或无法满足。

禁止仅因对象存在就标记 verified。

#### C. 旋转后的物体边界仍使用 AABB

SemanticObject.refresh_bounds() 使用 position + dimensions 计算轴对齐边界，rotation 未进入边界计算。旋转后的沙发、桌子、门和人物碰撞检测可能与真实几何不一致。

AABB 可以作为快速 broad-phase，但不能当成最终的旋转几何碰撞结论。至少需要 OBB/SAT 或胶囊体/关节空间碰撞检测。

#### D. 自动生成的锚点没有应用物体旋转

默认 SofaSeatLeft/Right、SofaFront 等 anchors 由 position 与 dimensions 推导，没有按物体 rotation 变换到世界坐标。沙发旋转 90/180 度后，锚点仍可能落在原方向。

这会导致“坐在沙发上”“手伸向桌面”等空间约束在旋转家具场景中失真。

#### E. save_semantic_scene 直接覆盖 JSON

语义场景的 save 使用直接 write_text，未见原子替换、expected_revision 或锁定状态的强制保护。SemanticScene 有 locked/version/parent_version 字段，但仅靠数据字段不足以形成不可变版本机制。

#### F. IK 是近似骨骼旋转，不是完整接触求解

two-bone IK 返回肩/肘 Euler 角，并对 yaw/pitch 做范围 clamp。contact clearance 通过简化的水平径向偏移防止手臂进入目标躯干；它不是完整的手掌朝向、肘部 pole vector、关节限位、双手协同、碰撞与接触动力学求解。

Foot locking 主要通过步态相位锁定布尔值、脚踝反向旋转和 pelvis 高度下限实现，不是世界空间足底位置约束求解。

这些算法适合低成本 previs，不适合承诺最终动作的物理真实性。

### 3.3 双人互动场景的 CineStage 表达要求

必须将一个角色的动作拆成独立控制通道：

1. Root transform：角色在场景中的位置与整体身体朝向。
2. Torso orientation：胸腔/躯干的独立朝向偏移。
3. Head orientation：头部目标与角度范围。
4. Eye gaze：注视对象/注视点、眼球偏移、注视切换时间。
5. Left hand target：左手目标锚点、手掌朝向、抓握/张开状态。
6. Right hand target：右手目标锚点、手掌朝向、抓握/张开状态。
7. Contact graph：谁接触谁、接触部位、接触起止时间、接触强度/类型。
8. Prop ownership：道具当前持有人、交接发起者/接收者、交接完成时刻。
9. Screen direction：镜头坐标系中的左右关系、轴线、180 度规则。
10. Performance intent：情绪、动作节奏、停顿、反应延迟和表演强度。

例如：
- 女角色身体保持朝向男角色；
- 女角色眼睛注视男角色眼睛；
- 女角色右手伸向男角色左手；
- 男角色身体不转身，只抬起左手接触；
- 两手在 2.4 秒建立接触，3.1 秒完成道具交接。

这些约束应交给舞台做空间/时序预演，真人视频模型负责皮肤、眼睛、手指、表情、重心微调和自然表演。

### 3.4 CineStage 决策

**复用：**
- 动作片段 DSL 的思路；
- action_tracks 时间区间；
- quaternion SLERP；
- gaze/contact 的显式字段；
- IK 作为可选 previs；
- foot lock 作为预演质量辅助；
- CameraSpec / Shot 级镜头描述。

**重做：**
- 导演意图 schema；
- 关系约束 solver；
- 接触与道具所有权状态机；
- 坐标系/屏幕方向模型；
- 旋转几何与碰撞验证；
- 场景版本锁定与原子保存。

**不复用为最终生成依据：**
- 现有 AABB 关系验证；
- facing/reaching 共用 yaw 的实现；
- 当前 IK 的“最终动作真实度”承诺。

---

## 4. Job Manager 与 Provider 任务链

### 4.1 已有能力

JobManager 采用 SQLite，包含：
- queued/running/succeeded/failed/cancelled；
- job_attempts；
- input_revision；
- input_parameters；
- idempotency_key 唯一约束；
- retry_safe；
- worker_owner；
- executor/completion metadata；
- WAL 与 busy_timeout；
- worker 线程执行；
- 启动时恢复中断任务；
- failed/cancelled 重试；
- provider task resume 的部分路径。

这是值得借鉴的持久化任务骨架。

AI video job 默认 retry_safe=false，是重要的安全默认值：失败后不能假设再次提交一定不会产生额外费用。

### 4.2 已确认的缺口

#### A. 没有 awaiting_approval 状态

JOB_STATES 只有 queued/running/succeeded/failed/cancelled。submit_job() 创建后，只要 executor 已注册，就直接 dispatch。

没有后端强制的：
- 用户授权记录；
- 估算费用与上限；
- 项目预算余额；
- Provider/model 白名单；
- 生成参数摘要确认；
- 授权有效期；
- 授权撤销；
- 超预算阻断。

因此“任务系统记录了成本”不能证明“系统控制了成本”。

#### B. API 可直接提交付费生成任务

server.py 的项目 generate、shot regenerate、keyframe generate-video 等路径可提交任务或直接调用 Provider。当前路由层未体现一个强制审批服务拦截所有付费执行入口。

更严重的是 film assembly executor 在执行 ProductionPlan 时，会直接对 ai_video/hybrid shot 调用 provider.generate_video() 和 retrieve_video()，而不是把每个外部调用重新交给统一审批/预算 orchestrator。这是潜在旁路。

CineStage 必须做到：任何付费 Provider 请求只能由唯一的 GenerationOrchestrator 发出；所有 HTTP/API/批量渲染/assembly/重试路径都必须经过它。

#### C. 幂等键不自动保证 Provider 请求幂等

Job 的 idempotency_key 只保证本地 job 创建去重。它不等于远端 Provider 请求的幂等键。

如果 Provider 已接受请求但客户端在拿到 task_id 前超时：
- 本地可能只记录 job failed；
- 远端可能已在运行并产生费用；
- 重试可能再次提交一份生成任务。

需要 provider_request_id / client_reference_id / provider_task_id 的持久化关联，优先使用 Provider 支持的 idempotency header/key；不支持时需要提交前后的 reconciliation 策略。

#### D. resume 依赖已知 provider_task_id

当前 worker 支持 resume_provider_task_id，但这只解决“本地已经保存了 Provider task ID”的恢复情形。若在 provider 接收任务后、持久化 task ID 前崩溃，仍然存在无法对账窗口。

#### E. 成本字段存在，但估算不构成预算锁

worker 会从 cost_metadata 或 provider.estimate_cost 读取估算成本，并记录 actual_cost。没有看到在提交前对预算做原子 reserve、在失败/取消后释放、成功后结算的账本事务。

并发任务可能同时看到相同剩余预算并一起提交。CineStage 应有 ledger：
- reserve；
- authorize；
- submit；
- reconcile；
- settle；
- release；
- refund/adjustment。

#### F. 批量 assembly 路径的审计记录可能不完整

exec_film_assembly 中的直接 Provider 调用没有沿用 exec_ai_video 的完整 generation_attempt 记录路径，至少本轮读取的代码片段没有体现相同的成本/attempt 记录。批量制作必须统一经过同一任务链，否则费用和输入输出追溯会出现缺口。

#### G. Provider 状态与任务状态不是一回事

JobManager 的 succeeded 只表示本地 executor 返回成功；远端 Provider 的 task status、视频下载、媒体校验、资产登记、视觉审核是不同阶段。建议 CineStage 使用更细粒度的内部状态：
- awaiting_approval；
- authorized；
- queued；
- submitting；
- submitted；
- provider_running；
- provider_succeeded；
- retrieving；
- validating；
- reviewing；
- succeeded；
- failed；
- cancelled；
- unknown_reconciliation_required。

特别是 unknown_reconciliation_required，避免将网络超时直接等同于“Provider 没有执行”。

### 4.3 Provider adapter 观察

`video_gen.py` 采用 capability contract，明确 image_reference、multiple_references、character_reference、first_frame、last_frame、video_reference、negative_prompt、seed、duration、resolution、aspect ratio、reference strength 的 supported/unsupported/unknown 状态。

这是很好的设计：导演系统应先读模型能力，再将意图编译成 Provider 请求，而不是假设所有模型支持相同参数。

但 Provider adapter 仍需加强：
- provider_task_id 与本地 job 的持久化映射；
- 幂等提交；
- 轮询退避和速率限制；
- webhook 与主动轮询的统一；
- 远端成功但本地下载失败的恢复；
- 下载文件大小、MIME、codec、时长和实际分辨率校验；
- 费用账单 reconciliation；
- Provider API 版本和模型能力快照；
- 错误分类与可恢复性判断。

API Key 通过环境变量/构造参数读取，Runway adapter 将 key 放在 Authorization header；Gemini 图像 Provider 当前实现将 API key 拼接在请求 URL query 中。CineStage 应优先使用 header，严禁将完整请求 URL、header 或异常响应中的凭证写入日志。

### 4.4 HTTP 本地服务授权观察

server.py 支持 AVFS_AUTH_TOKEN；若没有配置 token，`_is_authorized()` 默认允许访问。配置 token 时可通过 Bearer header，也支持 query token。

这是可选的本地服务保护，不是用户身份/项目权限/付费审批系统。CineStage 不能将本地 bearer token 视为生成任务授权。

### 4.5 CineStage 决策

**复用：**
- Job + JobAttempt 数据模型；
- SQLite 持久化任务；
- idempotency_key；
- retry_safe；
- worker_owner；
- Provider capability contract；
- provider_task_id resume；
- Provider/model/input/output/cost 元数据。

**重做：**
- 唯一 GenerationOrchestrator；
- 强制 Approval Gate；
- 原子预算 reserve/settle ledger；
- Provider submit/reconcile 状态机；
- 所有视频/图片/批量/重试路径统一进入审批；
- 请求级 idempotency；
- 不确定状态对账；
- 密钥托管与日志脱敏；
- 任务与资产快照绑定。

---

## 5. 关键架构建议：CineStage 统一任务生命周期

建议使用以下控制流：

```text
Director Request
   |
   v
Compile Generation Intent
   |
   v
Resolve Frozen Asset Snapshot
   |
   v
Select Provider + Model + Capability Check
   |
   v
Estimate Cost + Quality/Duration Constraints
   |
   v
Create Approval Record (awaiting_approval)
   |
   | user explicitly approves
   v
Atomic Budget Reservation
   |
   v
GenerationOrchestrator
   |
   +--> Persist provider_request_id
   |
   +--> Submit Provider Request
   |
   +--> Persist provider_task_id immediately
   |
   +--> Poll / Webhook / Reconcile
   |
   +--> Retrieve media
   |
   +--> Validate media + hash
   |
   +--> Vision / Continuity Review
   |
   +--> Register immutable output asset
   |
   +--> Settle actual cost
   |
   v
Completed Generation Record
```

所有绕过关键帧、Video-first、Keyframe-first、Director hybrid、批量生成和重生成都走同一 orchestrator。模式可以不同，任务治理不能分叉。

---

## 6. CineStage 必须建立的领域模型

### 6.1 AssetVersion

不可变版本实体，包含：
- asset_id；
- version_id；
- asset_type；
- content_manifest；
- content_hash；
- approval_status；
- source/provenance；
- created_at；
- parent_version_id；
- license/provenance metadata。

### 6.2 ShotAssetSnapshot

每个 shot 在生成时冻结：
- character versions；
- wardrobe/hair/accessory versions；
- environment/prop versions；
- style version；
- reference media hashes；
- prompt template version；
- director intent revision；
- provider/model capability snapshot。

### 6.3 DirectorIntent

必须独立表示：
- blocking；
- root facing；
- torso orientation；
- head target；
- eye gaze；
- left/right hand target；
- contacts；
- prop ownership/transfer；
- camera and screen direction；
- action timing；
- emotion/performance intent。

### 6.4 GenerationAuthorization

必须包含：
- user approval identity；
- intent hash；
- provider/model；
- duration/resolution/variants；
- estimated cost；
- max cost ceiling；
- currency；
- budget reservation id；
- expires_at；
- approval status；
- revoked_at。

批准的对象必须是精确请求摘要，而不是“允许 AI 生成”这种宽泛开关。

---

## 7. 风险优先级

| 优先级 | 风险 | CineStage 应对 |
|---|---|---|
| P0 | 付费 Provider 调用没有统一后端审批闸门 | 先建 GenerationOrchestrator + Approval Gate |
| P0 | Provider 提交后超时/崩溃可能重复扣费 | provider request id、task id 持久化和 reconciliation |
| P1 | 项目资产 JSON 直接覆盖，缺少原子写入与并发控制 | 事务化元数据 + 原子媒体写入 |
| P1 | facing/reaching_toward 语义混用 | 拆分 root/body/hand/gaze/contact |
| P1 | 空间关系只标 verified，未实际求解 | declared/solved/validated 状态机 |
| P1 | 旋转物体 AABB 与锚点不准确 | OBB/局部坐标锚点/几何验证 |
| P1 | 全局资产备份不覆盖完整项目依赖闭包 | project package + manifest + hash verify |
| P2 | 任务状态过粗，远端状态与本地状态混淆 | 增加 submitting/reconciling/retrieving/reviewing |
| P2 | IK/foot lock 只是近似预演 | 明确为可选 previs，不作为最终真人动作依据 |
| P2 | API Key 可能出现在 query URL | header 优先、日志脱敏、secret vault |

---

## 8. 复用决策矩阵

| AVFS 模块 | 决策 | 原因 |
|---|---|---|
| UnifiedAsset 数据概念 | 借鉴 | asset_id/version/hash 结构合理 |
| UnifiedAssetRegistry 文件实现 | 重写 | 非原子写入、并发保护不足 |
| GlobalAssetLibrary 数据模型 | 借鉴并扩展 | 固定版本引用有价值 |
| GlobalAssetLibrary backup/restore | 重写 | 不是完整项目快照，恢复原子性不足 |
| Bible / Asset Manifest | 借鉴 | 可形成 CineStage 资产圣经 |
| Film Schema | 选择性借鉴 | 当前语义与导演意图耦合不足 |
| Action Library | 借鉴动作词汇与时间轨道 | 适合 Animation Stage 预演 |
| Quaternion Timeline | 借鉴算法 | 可作为确定性预演能力 |
| Gaze / IK / Foot Lock | 选择性借鉴 | 仅用于舞台预演和空间约束辅助 |
| Semantic Scene Solver | 重写 | 关系求解与 verified 语义存在缺陷 |
| CameraSpec | 借鉴并扩展 | 需补镜头轴线、焦段/景别/构图意图 |
| Job / JobAttempt | 借鉴数据模型 | 持久化、attempt history 有价值 |
| JobManager | 重写编排层 | 无审批/预算/远端对账的强制入口 |
| Provider Capability Contract | 借鉴 | 有助于跨模型参数适配 |
| Provider adapters | 选择性借鉴 | 需统一幂等、重试、对账和密钥安全 |
| Film Assembly direct generation | 不复用 | 存在绕过统一生成治理的风险 |

---

## 9. 后续开发顺序

不要先移植代码。建议按以下顺序建立 CineStage 的正式核心契约：

1. **Asset Core v1**：不可变版本、内容 manifest、原子写入、项目快照、导入导出。
2. **Director Intent Schema v1**：根节点、躯干、头部、视线、双手、接触、道具交接、镜头轴线。
3. **Generation Orchestrator v1**：审批、预算 reserve、Provider submit、持久化 task id、reconciliation。
4. **Keyframe Engine**：使用冻结资产快照生成关键帧；关键帧可独立创建/审核/锁定。
5. **Video Engine**：支持 Video-first，不要求先有关键帧；但仍绑定 Director Intent 与资产快照。
6. **Animation Stage**：可选的空间调度与动作预演；不得成为真人视频生成的强制前置。
7. **Vision/Continuity Review**：检查人物身份、服装、道具、视线、手部目标、镜头轴线和跨镜头一致性。
8. **Editorial**：将关键帧、真人视频、音频和剪辑时间线整合为成片。

## 10. 审计限制与待验证清单

以下问题需要本地环境执行，不能仅凭远程源码读取作结论：

- UnifiedAssetRegistry 双进程并发登记同 asset_id 的压力测试；
- 在复制媒体后、保存 registry 前模拟崩溃；
- GlobalAssetLibrary 并发 create_new_version 的冲突与孤儿文件测试；
- SQLite WAL 下同时写库与导出备份的一致性测试；
- restore 中断后的回滚能力；
- REFERENCE/FORK 从 GlobalAsset 到 Bible 到 Film 的完整资产绑定测试；
- 双人面对面 + 单手伸向对方 + 对方不转身的场景验证；
- 旋转家具的 anchors、碰撞与相机可见性验证；
- IK 手掌朝向、肘部弯曲方向、双手交互与接触稳定性；
- Provider 提交成功但本地网络超时/进程崩溃后的费用对账；
- Gemini/Runway 实际状态轮询、下载失败恢复与真实成本字段；
- API Key 是否会进入异常日志、代理日志或客户端可见响应。

**最终判断：AVFS 已经提供不少可复用的原型能力，但资产一致性、导演动作语义和付费生成治理都还需要在 CineStage 中建立更严格的核心契约。CineStage 应吸收 AVFS 的经验，而不是继承其边界缺陷。**
