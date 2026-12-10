# 场景参考图提交、场景资产库与跨镜头连续性开发规范

状态：产品/架构强制要求（待实现与验收）  
日期：2026-12-10  
适用范围：剧本解析、场景管理、素材管理、分镜、AI Director、Prompt Studio、图像/视频生成、CelStudio 原生动画、项目导出与云端协作。

## 1. 产品原则（MUST）

1. **新场景首次出现，必须建立场景资产并提交场景参考图。** 当剧本解析发现一个此前不存在的故事地点，系统不得直接让镜头生成流程凭文字临时“想象”一个场景。必须创建待确认的场景条目，要求创作者上传/选择参考图，或先通过图像生成器生成候选场景图并由创作者确认。未确认前，该场景状态为 `reference_required`，相关镜头不得进入正式生成队列。
2. **同一故事地点必须有稳定、可复用的场景身份。** 后续剧本再次发生在该地点时，系统根据场景实体 ID 调用已经批准的场景参考图，而不是每个镜头重新生成一个相似但不同的背景。
3. **场景连续性由场景资产身份和状态管理保证，不依赖 LLM 每次“记得”。** 镜头必须显式绑定场景 ID、场景版本和所使用的参考资产 ID；不得只靠自由文本场景名称关联。
4. **复用不等于所有镜头使用完全相同的一张图。** 主场景建立稳定的空间结构、建筑/家具/地形、材质、色彩、固定陈设和风格锚点；镜头可按机位、景别、时间、天气、剧情变化调用相应视角图或状态变体，但变体必须从同一场景主资产派生并保留空间身份。
5. **参考图中的明确事实优先于 AI 推断。** AI 可以补足未定义的机位、镜头运动、环境动态、表演和光影变化；不得擅自改变场景布局、门窗位置、家具、道路走向、建筑结构、固定道具、色彩/材质风格等已锁定事实。
6. **故事明确要求场景改变时允许改变，但必须建立可追踪的新状态或新版本。** 例如夜晚转白天、房间被破坏、家具被移动、季节变化、火灾后现场。不得把剧情变化误判为模型漂移，也不得把无依据的漂移当成剧情变化。
7. 场景参考资产必须可追溯：原始文件、内容哈希、来源、上传者/生成器、批准状态、版本、派生关系和使用记录均需保留。

## 2. 用户工作流与交互要求

### 2.1 剧本导入与场景识别

- 导入剧本后，AI Director 将剧本拆解为场景（Scene）和镜头（Shot）。
- 场景识别应结合场景标题、地点描述、内外景、空间特征、时间段和上下文；同一地点不同时间/状态默认归入同一场景实体，除非创作者明确声明是新地点。
- 系统展示“场景清单”，每个场景至少显示：名称、剧本出现位置/场次、内/外景、地点描述、首次出现、参考图状态、连续性状态、关联镜头数。
- 对疑似重复地点提供“合并场景”建议；对同名但空间不同的地点提供“拆分场景”建议。自动识别只提出建议，不得静默合并或拆分已批准资产。

### 2.2 首次出现的新场景：强制参考图门禁

当场景没有已批准的主参考资产时：
- 场景卡片显示“需要场景参考图”，并说明是新地点首次出现。
- 提供上传本地图片、从项目素材库选择、从已有场景复制/派生、调用图像模型生成候选图四种入口。
- 上传/生成后，创作者可标注场景名称、空间布局、固定结构、固定陈设、材质、主色、时间/天气基准、不可改变项及允许变化项。
- AI 可分析参考图并生成场景说明、空间锚点和建议视角；必须区分“图像可见事实”“剧本明确事实”“AI 推断”。推断字段需显示置信度/待确认状态。
- 创作者确认后，参考图成为该场景的 Approved Master Reference（批准主参考图），写入场景资产库并生成不可变版本。
- 用户可以选择暂存未完成剧本，但不得将缺少必需场景参考图的镜头提交正式视频生成。允许预览文字分镜/占位 Animatic，但必须明确标记为占位内容。

### 2.3 后续场景调用

每个镜头进入 Prompt/生成前，系统按以下顺序解析场景参考：
1. 镜头显式绑定的场景实体 ID；
2. 该场景当前剧情时间点对应的已批准状态版本；
3. 与镜头机位/视角最匹配的已批准场景视角参考图；
4. 场景主参考图作为空间和风格锚点；
5. 项目 Visual Style Bible 与场景固定约束。

用户无需重复上传同一地点图片。若同一地点有多个视角，系统优先选取匹配视角，并可组合主参考图、视角图、平面图/空间图。若找不到适配视角，应提示“缺少该机位参考”，建议从主场景派生新视角，而不是错误调用其他场景。

### 2.4 场景资产管理界面

场景工作区至少包含：
- 场景主参考图（可见、可替换但替换会创建新版本）；
- 视角库（正面、反面、侧面、俯视、入口、关键区域等，按实际场景选择）；
- 空间布局/平面图或简化空间锚点（可选但推荐）；
- 固定元素清单（建筑结构、门窗、家具、固定道具、地形、标识等）；
- 可变元素清单（灯光、天气、临时陈设、人群、剧情道具等）；
- 时间/天气/剧情状态版本；
- 关联剧本场次、镜头、生成 take 和原生动画场景；
- 来源、哈希、版本、审批历史和变更对比。

替换主参考图不得覆盖历史版本；旧镜头必须保留其生成时使用的参考版本，除非用户主动发起全局更新/重新生成。

## 3. 场景数据模型（规范性建议）

场景资产与镜头引用必须使用稳定 ID，不以名称作为主键。建议新增版本化实体：

### 3.1 SceneEntity

- `scene_id`: 项目内稳定唯一 ID。
- `canonical_name`: 标准场景名称。
- `aliases`: 剧本中的别名/简称。
- `description`: 场景叙述。
- `interior_exterior`: interior | exterior | mixed | unknown。
- `location_type`: house、street、office、forest 等可扩展标签。
- `story_time_scope`: 故事时间范围/首次出现信息。
- `identity_anchors`: 不随普通镜头变化的空间身份锚点。
- `fixed_elements`: 已确认不可随意变化的结构/陈设。
- `variable_elements`: 可按剧情/时间变化的元素。
- `style_bible_ref`: 项目视觉风格圣经引用。
- `reference_status`: reference_required | draft | approved | needs_review | archived。
- `active_version_id`: 当前批准版本。
- `source_script_refs`: 剧本场次/段落来源。

### 3.2 SceneReferenceAsset

- `asset_id`, `scene_id`, `scene_version_id`；
- `role`: master_establishing | view_angle | floor_plan | layout | detail | lighting_state | weather_state | temporal_state | continuity_plate；
- `viewpoint`: camera position/direction 或文字描述；未知则留空；
- `image_uri` / 媒体引用、MIME、尺寸、内容 SHA-256；
- `origin`: creator_upload | generated_candidate | imported_project | extracted_frame；
- `source_prompt`, `model/provider/version`（若为生成资产）；
- `approval`: pending | approved | rejected；
- `provenance`: 来源对象、证据、创建者、时间和修订；
- `derived_from_asset_ids`: 派生关系；
- `locked_facts` 与 `uncertain_details`。

### 3.3 SceneState / SceneVersion

场景的不同剧情状态不得通过覆盖主参考图实现。状态需有：
- `state_id`, `scene_id`, `base_version_id`；
- `story_time`、`day_phase`、`weather`、`season`；
- `narrative_changes`: 剧情明确要求的变化；
- `preserved_anchors`: 必须继承的空间锚点；
- `changed_elements`: 被改变的元素及其原因/剧本依据；
- `reference_asset_ids`: 对应状态参考图；
- `approval` 和版本历史。

同一场景的“夜晚版本”“雨天版本”“被破坏版本”应关联同一 `scene_id`，并通过不同 `state_id` / version 表达。

### 3.4 ShotSceneBinding

每个镜头需保存：
- `shot_id`, `scene_id`, `scene_version_id`, `scene_state_id`；
- `selected_reference_asset_ids`（一个或多个）；
- `reference_selection_reason`；
- `required_viewpoint`；
- `continuity_constraints`；
- `binding_origin` 和字段级 provenance；
- `binding_revision`。

若剧本镜头没有明确场景绑定，系统先由剧本上下文推断候选并要求确认；不得仅凭相同场景名称字符串直接绑定。

## 4. AI Director 与视觉理解流程

1. **Scene detection**：从剧本提取场景切换、地点、时间、天气、环境状态和重复地点线索。
2. **Entity resolution**：将每次场景出现匹配到现有 `scene_id`；新地点创建待参考场景；有歧义时显示候选并请求确认。
3. **Reference gate**：检查该场景是否有已批准主参考图；没有则阻止正式生成并触发提交流程。
4. **Vision observation**：视觉模型按图分别提取可见结构、空间关系、布局、材质、色彩、固定物件、视角和不确定项；不推断画面之外的空间。
5. **Scene bible synthesis**：融合创作者确认、剧本事实、参考图观察和项目风格，生成场景说明与固定/可变元素表。
6. **Shot binding**：每个镜头绑定场景版本、状态和适用视角参考图。
7. **Continuity resolution**：比较当前镜头与前后镜头的场景身份、状态、空间锚点、固定元素、时间/天气变化；对冲突提出警告。
8. **Prompt compilation**：把场景身份和参考图作为结构化输入交给视频模型；I2V 模式避免冗余重述画面静态事实，强调需要发生的动作，同时明确保持场景布局和视觉身份。
9. **Native animation compilation**：相同场景实体可映射到 CelStudio 原生 Stage/背景/图层/摄像机设置，保持同一空间资产跨镜头复用。
10. **Take review**：生成结果按空间结构、固定元素、视角、风格、状态变化逐项检查；失败时只修复对应维度，原始 Prompt 和 Take 不可变。

视觉模型只提供 observation，不直接批准场景主资产；场景主参考图和重大空间变更必须由创作者确认。

## 5. 场景连续性规则与冲突处理

### 5.1 必须保持的默认约束
- 建筑外形、房间拓扑、门窗和出入口位置；
- 墙面、地面、天花板、主要材质和固定色彩方案；
- 固定家具、固定陈设、标志性物件的位置关系；
- 道路、山体、树木、地标等外景空间关系；
- 主要光源位置（除非时间/剧情状态改变）；
- 与相邻镜头一致的空间方向、人物进出路径和轴线关系；
- 项目全局视觉风格与该场景专属风格锚点。

### 5.2 允许变化但必须有依据
- 日夜、天气、季节、自然光和人工灯光状态；
- 剧情要求的破坏、火灾、积水、血迹、家具移动、门窗开关；
- 临时道具、人物、群众、车辆和可移动物件；
- 镜头角度、景别、焦段、景深和构图；
- 剧情明确要求的场景装修/时间跳跃。

### 5.3 自动检测与提示
- 镜头绑定了不同 `scene_id`，但剧本表明是同一地点：高优先级冲突。
- 同一 `scene_id` 下固定锚点无剧情依据发生变化：高优先级连续性警告。
- 当前状态与剧本时间/天气不一致：中高优先级警告。
- 缺少适配视角参考：提示补充视角，不应自动换成其他场景。
- 参考图之间相互冲突：列出冲突字段与对应图片，交由创作者选择。
- 生成结果偏离已锁定场景事实：标记失败维度，支持定向重试。

不得把 AI 视觉相似度分数当成唯一连续性判断；需结合结构化锚点、资产绑定、视觉比较和剧本状态。

## 6. Prompt 与多模型调用约束

Provider-neutral prompt context 至少包含：
- canonical scene identity/name/description；
- scene_id/version/state_id；
- selected reference roles 与 asset IDs/hash；
- fixed spatial anchors；
- variable state details；
- creator-locked constraints；
- shot-specific viewpoint/camera/action；
- continuity with previous/next shots；
- unresolved questions and warnings。

模型适配器可改变字段序列化、语法、长度和支持的参考图输入方式，但不得改变场景实体身份、批准锚点和创作者意图。不同视频模型的参考图数量/角色/首尾帧能力必须通过版本化 capability manifest 检查；不支持的参考输入要明确警告，不可静默丢弃。

## 7. 与现有 CineStage 模块的集成点

- `StructuredShotIntent`: 增加 `scene_id`、`scene_version_id`、`scene_state_id`、场景参考绑定和场景连续性约束；保持旧项目兼容迁移。
- `ReferenceObservation` / `ReferencePromptBuilder`: 支持 scene reference role、空间锚点、区域证据、SHA-256 和批准状态；Observation 与 Creator Approval 分离。
- `VisualStyleBible`: 项目级风格继承至 SceneEntity，场景可追加局部风格但不能无意覆盖项目风格。
- `TemplateHub` / PromptRecipe: 模板可推荐场景建立/视角生成流程，但模板不能覆盖用户锁定场景事实。
- `ShotTake`: 记录每次生成使用的 scene_id/version/state/reference asset IDs 与 hash，保证复现。
- CelStudio native animation bridge: 同一场景 ID 对应可复用的背景/Stage 资源；不同镜头只改变机位、景别、灯光和明确的状态变量。
- Desktop/Cloud Runtime: 使用相同 Scene/Asset/Binding 契约；本地与云端引用同一逻辑资产 ID，存储 URI 可由运行时适配器解析。

## 8. MVP 开发顺序

### P0 — 阻止场景漂移的最小闭环
1. 场景实体表与稳定 `scene_id`。
2. 剧本场景识别与重复地点候选匹配。
3. 新场景参考图必填门禁和场景清单 UI。
4. 上传/选择参考图、哈希、批准状态和版本化。
5. 镜头绑定 scene_id + 主参考图 ID。
6. 生成前 preflight：缺参考图/未批准/场景冲突时阻止正式生成。
7. Take 保存场景引用和版本快照。

### P1 — 多视角和剧情状态
1. 场景视角库、平面图/空间锚点。
2. 时间/天气/季节/剧情状态版本。
3. 自动选择适配场景参考图并显示选择原因。
4. 前后镜头连续性检查和冲突审阅 UI。
5. 场景 Prompt 编译与 provider capability preflight。

### P2 — 智能场景维护
1. 本地 VLM 与云端 VLM 统一视觉观察接口。
2. 从主参考图生成候选视角/状态变体，创作者批准后入库。
3. 生成结果场景一致性评估与局部重试。
4. 场景资产跨项目复用、云端同步和权限管理。

## 9. 验收标准（必须自动化测试）

1. 剧本首次出现新地点时创建 `reference_required` 场景，正式视频生成被阻止。
2. 上传并批准主参考图后，相关镜头可通过 preflight。
3. 同一地点在后续场次再次出现时绑定同一 `scene_id`，不创建重复场景。
4. 相同场景的不同机位可选择不同 view asset，但必须继承相同 scene identity/version。
5. 没有适配视角时提示缺失，不允许自动绑定无关场景参考图。
6. 场景主参考图更新创建新版本；既有 Take 仍引用旧版本和原始 hash。
7. 夜晚/雨天/破坏状态变更保留相同 `scene_id`，且必须有状态变化依据和批准记录。
8. AI 推断不得锁定空间事实；创作者锁定的门窗、布局、固定家具等不得被 Prompt compiler 或模板覆盖。
9. 两张冲突参考图触发冲突提示，不能静默合并。
10. 生成 Take 记录所有场景参考资产 ID、版本和哈希，可追溯复现。
11. I2V Prompt 不重复臆造静态场景细节，同时明确要求保持参考图中场景结构。
12. 原生动画和 AI 视频使用相同 scene_id 与场景状态语义。
13. 本地运行时与云端运行时对同一项目得到相同场景绑定和连续性检查结果。
14. 用户明确要求创建新地点时，系统允许创建新 scene_id；不能强行复用旧场景。

## 10. 非目标与实现边界

- 本规范不要求完整 3D 场景重建；2D/2.5D 背景、参考图、平面图和空间锚点即可满足 MVP。
- 不要求用户为每个镜头重新提交场景图；目标是首次建立、后续自动检索复用。
- 不允许把生成候选图未经批准直接当作权威场景参考。
- 不允许模型仅凭文字“记忆”维持长剧集场景连续性。
- 不允许覆盖历史场景版本或历史 Take 的输入快照。
- 本文是开发规范，不代表上述功能已经实现；实现状态必须以代码、测试和实际运行记录为准。
