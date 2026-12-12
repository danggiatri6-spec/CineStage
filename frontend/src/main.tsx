import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

type Shot = {
  id?: string;
  name?: string;
  title?: string;
  duration?: number;
  actions?: Array<Record<string, unknown>>;
  actors?: Array<{ id?: string }>;
  props?: Array<{ id?: string }>;
  [key: string]: unknown;
};
type Timeline = {
  episode_id?: string;
  revision?: number;
  fps?: number;
  width?: number;
  height?: number;
  duration?: number;
  shots?: Shot[];
};
type AudioClip = {
  clip_id: string; path: string; start_frame: number; source_in_sample: number;
  source_out_sample?: number | null; gain_db: number; pan: number;
  fade_in_frames: number; fade_out_frames: number;
};
type AudioTrack = { track_id: string; gain_db: number; muted: boolean; clips: AudioClip[] };
type AudioProject = { schema_version: number; revision: number; fps_num: number; fps_den: number; sample_rate: number; channels: number; tracks: AudioTrack[] };
type AudioWaveform = { total_samples: number; sample_rate: number; peaks: Array<{ channels: Array<{ min: number; max: number }> }> };
type VerbParameter = { name: string; required?: boolean; default?: unknown };
type VerbDefinition = { name: string; doc?: string; params?: VerbParameter[] };
type Catalogue = {
  verbs?: Record<string, VerbDefinition[]>;
  channels?: Record<string, unknown>;
  expressions?: unknown[];
  eases?: unknown[];
  [key: string]: unknown;
};
type BibleReference = { reference_id: string; role: string; view?: string | null; approved: boolean };
type BibleVersion = { version_id: string; version_number: number; description?: string; source_version_id?: string | null; approved: boolean; locked: boolean; reference_images?: BibleReference[] };
type BibleAsset = { asset_id: string; entity_id: string; kind: string; canonical_name: string; description?: string; active_version_id?: string | null; versions?: BibleVersion[] };
type AssetBibleData = { bible_id: string; project_id: string; revision: number; assets: BibleAsset[]; relationships?: Array<{ relationship_id: string; source_entity_id: string; target_entity_id: string; kind: string; required: boolean; notes?: string }> };
type GenerationSnapshot = { snapshot: { snapshot_id: string; assets: Array<{ entity_id: string; version_id: string; reference_images: string[] }> }; snapshot_sha256: string; bible_revision: number };

function App() {
  const [seriesId, setSeriesId] = useState("");
  const [episodeId, setEpisodeId] = useState("");
  const [token, setToken] = useState("");
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [audioProject, setAudioProject] = useState<AudioProject | null>(null);
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [audioMediaPath, setAudioMediaPath] = useState("");
  const [audioStartFrame, setAudioStartFrame] = useState("0");
  const [selectedAudioTrack, setSelectedAudioTrack] = useState("");
  const [audioBusy, setAudioBusy] = useState(false);
  const [audioWaveforms, setAudioWaveforms] = useState<Record<string, AudioWaveform>>({});
  const [audioZoom, setAudioZoom] = useState(80);
  const [audioHistoryBusy, setAudioHistoryBusy] = useState(false);
  const [selectedAudioClipIds, setSelectedAudioClipIds] = useState<string[]>([]);
  const audioDragRef = useRef<{
    trackId: string; clipId: string; startX: number; startFrame: number;
    mode: "move" | "trim-start" | "trim-end"; sourceIn: number; sourceOut: number | null; mediaTotal: number | null;
  } | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const audioBuffersRef = useRef<Map<string, AudioBuffer>>(new Map());
  const audioSourcesRef = useRef<AudioScheduledSourceNode[]>([]);
  const audioClockRef = useRef<{ startedAt: number; offset: number } | null>(null);
  const lastFrameRequestRef = useRef(0);
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [selectedShot, setSelectedShot] = useState("");
  const [previewTime, setPreviewTime] = useState("0");
  const [playheadSeconds, setPlayheadSeconds] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [frameUrl, setFrameUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [connected, setConnected] = useState(false);
  const [durationDraft, setDurationDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [verbGroup, setVerbGroup] = useState("actor");
  const [verbName, setVerbName] = useState("");
  const [actionTarget, setActionTarget] = useState("");
  const [parameterDrafts, setParameterDrafts] = useState<Record<string, string>>({});
  const [editingActionIndex, setEditingActionIndex] = useState<number | null>(null);
  const [rawActionMode, setRawActionMode] = useState(false);
  const [rawActionDraft, setRawActionDraft] = useState("");
  const [bibleId, setBibleId] = useState("");
  const [assetBible, setAssetBible] = useState<AssetBibleData | null>(null);
  const [generationSnapshot, setGenerationSnapshot] = useState<GenerationSnapshot | null>(null);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [bibleLoading, setBibleLoading] = useState(false);
  const [reviewingReference, setReviewingReference] = useState<string | null>(null);
  const [referencePreviews, setReferencePreviews] = useState<Record<string, string>>({});
  const [uploadAssetId, setUploadAssetId] = useState("");
  const [uploadRole, setUploadRole] = useState("identity");
  const [uploadView, setUploadView] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadingReference, setUploadingReference] = useState(false);
  const [firstFrameReviewId, setFirstFrameReviewId] = useState("");
  const [firstFrameSelectedRefs, setFirstFrameSelectedRefs] = useState<string[]>([]);
  const [firstFrameInstruction, setFirstFrameInstruction] = useState("保留角色身份、服装、道具与场景空间关系；融合参考图中一致的视觉元素，生成适合本镜头起始状态的电影构图。");
  const [firstFrameLockedFacts, setFirstFrameLockedFacts] = useState("角色面部与发型保持一致\n服装颜色与款式保持一致\n场景布局与主要道具保持一致");
  const [firstFrameForbidden, setFirstFrameForbidden] = useState("不得增加或删除主要角色\n不得改变角色身份、服装或关键道具");

  const [firstFrameReview, setFirstFrameReview] = useState<{
    review_id: string; project_id: string; episode_id: string; shot_id: string;
    status: string; composition_instruction: string; locked_facts: string[];
    forbidden_changes: string[]; source_reference_ids: string[];
    source_reference_hashes: string[];
    artifact: { uri: string; content_sha256: string; mime_type: string; width: number; height: number; renderer_id: string; workflow_version: string };
  } | null>(null);
  const [firstFrameBusy, setFirstFrameBusy] = useState(false);
  const [firstFramePlan, setFirstFramePlan] = useState("");
  const [firstFrameRevisionId, setFirstFrameRevisionId] = useState("");
  const [firstFrameRevisions, setFirstFrameRevisions] = useState<Array<{ revision_id: string; status: string; shot_id: string; created_at: string; content_sha256: string }>>([]);
  const [firstFrameRevisionsLoading, setFirstFrameRevisionsLoading] = useState(false);
  const [firstFrameVideoModels, setFirstFrameVideoModels] = useState<Array<{ provider_id: string; model_id: string; supported_modes: string[] }>>([]);
  const [firstFrameVideoModel, setFirstFrameVideoModel] = useState("");
  const [firstFrameAuthorization, setFirstFrameAuthorization] = useState<Record<string, unknown> | null>(null);
  const [firstFrameJob, setFirstFrameJob] = useState<Record<string, unknown> | null>(null);
  const [firstFrameJobKey, setFirstFrameJobKey] = useState("");
  const [firstFrameVideoUrl, setFirstFrameVideoUrl] = useState("");
  const [keyframeAssetVersion, setKeyframeAssetVersion] = useState("");
  const [keyframeTimestamp, setKeyframeTimestamp] = useState("1");
  const [keyframeRole, setKeyframeRole] = useState("identity");
  const [keyframeView, setKeyframeView] = useState("");
  const [keyframeBusy, setKeyframeBusy] = useState(false);
  const [keyframeImportResult, setKeyframeImportResult] = useState<Record<string, unknown> | null>(null);

  useEffect(() => () => {
    if (firstFrameVideoUrl) URL.revokeObjectURL(firstFrameVideoUrl);
  }, [firstFrameVideoUrl]);

  useEffect(() => () => {
    for (const source of audioSourcesRef.current) {
      try { source.stop(); } catch { /* source may already have ended */ }
      try { source.disconnect(); } catch { /* already disconnected */ }
    }
    audioSourcesRef.current = [];
    const context = audioContextRef.current;
    audioContextRef.current = null;
    if (context && context.state !== "closed") void context.close();
  }, []);

  const headers = useMemo<HeadersInit>(() => {
    const value = new Headers();
    if (token.trim()) value.set("Authorization", `Bearer ${token.trim()}`);
    return value;
  }, [token]);

  const request = async (url: string, init: RequestInit = {}) => {
    const mergedHeaders = new Headers(headers);
    new Headers(init.headers).forEach((value, key) => mergedHeaders.set(key, value));
    const response = await fetch(url, { ...init, headers: mergedHeaders });
    if (!response.ok) {
      const body = await response.json().catch(() => null) as { detail?: unknown } | null;
      const detail = typeof body?.detail === "string" ? body.detail : response.statusText;
      throw new Error(`HTTP ${response.status}: ${detail}`);
    }
    return response;
  };

  const createFirstFrameReview = async () => {
    if (!assetBible || !episodeId.trim() || !selectedShot) {
      setError("請先載入 Asset Bible 與 Episode，並在時間線選擇一個鏡頭。"); return;
    }
    const candidates = assetBible.assets.flatMap((asset) => {
      const version = asset.versions?.find((item) => item.version_id === asset.active_version_id);
      if (!version?.approved) return [];
      return (version.reference_images ?? [])
        .filter((reference) => reference.approved && firstFrameSelectedRefs.includes(reference.reference_id))
        .map((reference) => ({ asset, version, reference }));
    });
    if (candidates.length < 2) { setError("至少選擇兩張已批准的角色／場景／道具參考圖。"); return; }
    setFirstFrameBusy(true); setError(""); setFirstFrameAuthorization(null); setFirstFrameJob(null); setFirstFrameJobKey("");
    try {
      const response = await request("/api/v1/first-frames/reviews", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          bible_id: assetBible.bible_id,
          project_id: assetBible.project_id,
          episode_id: episodeId.trim(),
          shot_id: selectedShot,
          // Send opaque IDs only. The API resolves ownership, active version,
          // approval, role, URI and digest from the tenant's trusted asset repository.
          references: candidates.map(({ reference }) => ({
            reference_id: reference.reference_id,
          })),
          composition_instruction: firstFrameInstruction.trim(),
          locked_facts: firstFrameLockedFacts.split("\n").map((value) => value.trim()).filter(Boolean),
          forbidden_changes: firstFrameForbidden.split("\n").map((value) => value.trim()).filter(Boolean),
        }),
      });
      const review = await response.json();
      setFirstFrameReviewId(review.review_id);
      setFirstFrameReview(review);
      setFirstFrameAuthorization(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "首幀合成請求失敗");
    } finally { setFirstFrameBusy(false); }
  };

  const loadFirstFrameReview = async () => {
    const id = firstFrameReviewId.trim();
    if (!id) { setError("請輸入 First-frame Review ID。"); return; }
    setFirstFrameBusy(true); setError(""); setFirstFrameAuthorization(null); setFirstFrameJob(null); setFirstFrameJobKey("");
    try {
      const response = await request(`/api/v1/first-frames/reviews/${encodeURIComponent(id)}`);
      setFirstFrameReview(await response.json());
    } catch (err) {
      setFirstFrameReview(null);
      setError(err instanceof Error ? err.message : "首幀審核載入失敗");
    } finally { setFirstFrameBusy(false); }
  };

  const approveFirstFrameReview = async () => {
    if (!firstFrameReview) return;
    setFirstFrameBusy(true); setError("");
    try {
      const response = await request(`/api/v1/first-frames/reviews/${encodeURIComponent(firstFrameReview.review_id)}/approve`, { method: "POST" });
      await response.json(); // server confirms the approval; the UI reads current state below.
      const refreshed = await request(`/api/v1/first-frames/reviews/${encodeURIComponent(firstFrameReview.review_id)}`);
      setFirstFrameReview(await refreshed.json());
      // Approval is a separate review state, not a video execution receipt.
      // Never expose the approval token as if it were a job authorization.
      setFirstFrameAuthorization(null);
      setFirstFrameJob(null);
      setFirstFrameJobKey("");
    } catch (err) { setError(err instanceof Error ? err.message : "首幀批准失敗"); }
    finally { setFirstFrameBusy(false); }
  };

  const loadFirstFrameRevisions = async () => {
    if (!firstFrameReview) return;
    setFirstFrameRevisionsLoading(true); setError("");
    try {
      const query = new URLSearchParams({ shot_id: firstFrameReview.shot_id });
      const response = await request(`/api/v1/director/revisions?${query.toString()}`);
      const payload = await response.json() as { revisions?: Array<{ revision_id: string; status: string; shot_id: string; created_at: string; content_sha256: string }> };
      const revisions = payload.revisions ?? [];
      setFirstFrameRevisions(revisions);
      if (firstFrameRevisionId && !revisions.some((item) => item.revision_id === firstFrameRevisionId)) {
        setFirstFrameRevisionId("");
      }
    } catch (err) { setError(err instanceof Error ? err.message : "讀取已批准 Director revisions 失敗"); }
    finally { setFirstFrameRevisionsLoading(false); }
  };

  const loadFirstFrameVideoModels = async () => {
    setFirstFrameRevisionsLoading(true); setError("");
    try {
      const response = await request("/api/v1/director/provider-capabilities");
      const payload = await response.json() as { capabilities?: Array<{ provider_id: string; model_id: string; supported_modes: string[] }> };
      const models = (payload.capabilities ?? []).filter((item) =>
        item.provider_id === "ltx" && item.model_id.startsWith("ltx-2-5-") && item.supported_modes.includes("video"));
      setFirstFrameVideoModels(models);
      if (firstFrameVideoModel && !models.some((item) => `${item.provider_id}/${item.model_id}` === firstFrameVideoModel)) {
        setFirstFrameVideoModel("");
      }
    } catch (err) { setError(err instanceof Error ? err.message : "讀取 LTX 模型目錄失敗"); }
    finally { setFirstFrameRevisionsLoading(false); }
  };

  const compileFirstFrameExecutionPlan = async () => {
    if (!firstFrameReview || !firstFrameRevisionId || !assetBible || !firstFrameVideoModel) {
      setError("請選擇已批准的 Director Revision、Asset Bible 與 LTX 模型。"); return;
    }
    const [provider_id, model_id] = firstFrameVideoModel.split("/", 2);
    setFirstFrameBusy(true); setError(""); setFirstFrameAuthorization(null); setFirstFrameJob(null);
    try {
      const response = await request(`/api/v1/director/revisions/${encodeURIComponent(firstFrameRevisionId)}/execution-plan`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          bible_id: assetBible.bible_id, provider_id, model_id, mode: "video",
          aspect_ratio: "16:9", resolution: "1080p",
        }),
      });
      const plan = await response.json();
      setFirstFramePlan(JSON.stringify(plan, null, 2));
    } catch (err) { setError(err instanceof Error ? err.message : "Director execution plan 自動編譯失敗"); }
    finally { setFirstFrameBusy(false); }
  };

  const authorizeFirstFrameVideo = async () => {
    if (!firstFrameReview || !firstFramePlan.trim() || !firstFrameRevisionId.trim()) {
      setError("請提供已審核的 Director execution plan JSON 和 revision ID。"); return;
    }
    let executionPlan: unknown;
    try { executionPlan = JSON.parse(firstFramePlan); }
    catch { setError("Execution plan 必須是有效 JSON。"); return; }
    setFirstFrameBusy(true); setError("");
    try {
      const response = await request(
        `/api/v1/first-frames/reviews/${encodeURIComponent(firstFrameReview.review_id)}/video-authorization`,
        { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ execution_plan: executionPlan, revision_id: firstFrameRevisionId.trim() }) },
      );
      setFirstFrameAuthorization(await response.json());
      setFirstFrameJob(null);
      setFirstFrameJobKey("");
    } catch (err) { setError(err instanceof Error ? err.message : "影片授權建立失敗"); }
    finally { setFirstFrameBusy(false); }
  };

  const submitFirstFrameVideoJob = async () => {
    const authorization = firstFrameAuthorization;
    const executionPlan = authorization?.execution_plan;
    const receipt = authorization?.receipt;
    if (!authorization || !executionPlan || typeof receipt !== "string" || !receipt || !firstFrameRevisionId.trim()) {
      setError("請先取得有效的伺服器影片授權收據。"); return;
    }
    const idempotencyKey = firstFrameJobKey || crypto.randomUUID();
    setFirstFrameJobKey(idempotencyKey);
    setFirstFrameBusy(true); setError("");
    try {
      const response = await request("/api/v1/execution/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          execution_plan: executionPlan,
          revision_id: firstFrameRevisionId.trim(),
          receipt,
          route: "video",
          idempotency_key: idempotencyKey,
        }),
      });
      const result = await response.json() as { job?: Record<string, unknown> };
      if (!result.job) throw new Error("伺服器未返回 execution job");
      setFirstFrameJob(result.job);
      if (result.job.status === "succeeded" && typeof result.job.job_id === "string") await loadFirstFrameVideoPreview(result.job.job_id);
    } catch (err) { setError(err instanceof Error ? err.message : "提交影片生成任務失敗"); }
    finally { setFirstFrameBusy(false); }
  };

  const loadFirstFrameVideoPreview = async (jobId: string) => {
    const response = await request(`/api/v1/execution/jobs/${encodeURIComponent(jobId)}/video`);
    const blob = await response.blob();
    if (!blob.size || (blob.type && blob.type !== "video/mp4")) throw new Error("伺服器返回的影片預覽格式無效。");
    const nextUrl = URL.createObjectURL(blob);
    setFirstFrameVideoUrl((previous) => { if (previous) URL.revokeObjectURL(previous); return nextUrl; });
  };

  const refreshFirstFrameVideoJob = async () => {
    const jobId = firstFrameJob?.job_id;
    if (typeof jobId !== "string" || !jobId) return;
    setFirstFrameBusy(true); setError("");
    try {
      const response = await request(`/api/v1/execution/jobs/${encodeURIComponent(jobId)}`);
      const updated = await response.json() as Record<string, unknown>;
      setFirstFrameJob(updated);
      if (updated.status === "succeeded" && typeof updated.job_id === "string") await loadFirstFrameVideoPreview(updated.job_id);
    } catch (err) { setError(err instanceof Error ? err.message : "讀取影片生成狀態失敗"); }
    finally { setFirstFrameBusy(false); }
  };

  const importGeneratedVideoKeyframe = async () => {
    const jobId = firstFrameJob?.job_id;
    if (typeof jobId !== "string" || !jobId || !assetBible || !keyframeAssetVersion) {
      setError("請選擇已完成的影片任務、Asset Bible 素材版本。"); return;
    }
    const [assetId, versionId] = keyframeAssetVersion.split("/", 2);
    if (!assetId || !versionId) { setError("素材版本選擇無效。"); return; }
    const timestamp = Number(keyframeTimestamp);
    if (!Number.isFinite(timestamp) || timestamp < 0) { setError("關鍵影格時間必須是大於或等於 0 的秒數。"); return; }
    setKeyframeBusy(true); setError(""); setKeyframeImportResult(null);
    try {
      const response = await request(
        `/api/v1/assets/bibles/${encodeURIComponent(assetBible.bible_id)}/assets/${encodeURIComponent(assetId)}/versions/${encodeURIComponent(versionId)}/references/from-job/${encodeURIComponent(jobId)}`,
        { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_revision: assetBible.revision, timestamp_seconds: timestamp, role: keyframeRole, view: keyframeView.trim() || null }) },
      );
      const result = await response.json() as Record<string, unknown>;
      setKeyframeImportResult(result);
      await loadAssetBible();
      setKeyframeAssetVersion("");
    } catch (err) { setError(err instanceof Error ? err.message : "關鍵影格匯入失敗"); }
    finally { setKeyframeBusy(false); }
  };

  useEffect(() => {
    const jobId = firstFrameJob?.job_id;
    const status = String(firstFrameJob?.status ?? "");
    if (typeof jobId !== "string" || !jobId || !["queued", "submitted", "running", "retrying"].includes(status)) return;
    const timer = window.setInterval(() => {
      if (!firstFrameBusy) void refreshFirstFrameVideoJob();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [firstFrameJob?.job_id, firstFrameJob?.status, firstFrameBusy]);

  const loadGenerationSnapshot = async () => {
    if (!assetBible) return;
    setSnapshotLoading(true);
    setError("");
    try {
      const response = await request(`/api/v1/assets/bibles/${encodeURIComponent(assetBible.bible_id)}/snapshot`);
      const snapshot = await response.json() as GenerationSnapshot;
      setGenerationSnapshot(snapshot);
    } catch (err) {
      setGenerationSnapshot(null);
      setError(err instanceof Error ? err.message : "生成快照建立失敗");
    } finally {
      setSnapshotLoading(false);
    }
  };

  const loadAssetBible = async () => {
    if (!bibleId.trim()) {
      setError("請輸入 Asset Bible ID。");
      return;
    }
    setBibleLoading(true);
    setError("");
    try {
      const response = await request(`/api/v1/assets/bibles/${encodeURIComponent(bibleId.trim())}`);
      const data = await response.json() as AssetBibleData;
      setAssetBible(data);
      setGenerationSnapshot(null);
    } catch (err) {
      setAssetBible(null);
      setError(err instanceof Error ? err.message : "Asset Bible 載入失敗");
    } finally {
      setBibleLoading(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    const urls: Record<string, string> = {};
    const load = async () => {
      if (!assetBible) { setReferencePreviews({}); return; }
      const approvedReferences = assetBible.assets.flatMap((asset) =>
        (asset.versions ?? []).flatMap((version) =>
          (version.reference_images ?? []).map((reference) => ({ referenceId: reference.reference_id })),
        ),
      );
      await Promise.all(approvedReferences.map(async ({ referenceId }) => {
        try {
          const response = await request(
            `/api/v1/assets/bibles/${encodeURIComponent(assetBible.bible_id)}/media/${encodeURIComponent(referenceId)}`,
          );
          urls[referenceId] = URL.createObjectURL(await response.blob());
        } catch { /* unavailable media stays represented by its metadata */ }
      }));
      if (cancelled) Object.values(urls).forEach(URL.revokeObjectURL);
      else setReferencePreviews(urls);
    };
    void load();
    return () => {
      cancelled = true;
      Object.values(urls).forEach(URL.revokeObjectURL);
    };
  }, [assetBible, token]);

  const mutateAssetVersion = async (
    assetId: string, versionId: string, action: "create" | "approve" | "lock",
  ) => {
    if (!assetBible) return;
    setSaving(true);
    setError("");
    try {
      const base = `/api/v1/assets/bibles/${encodeURIComponent(assetBible.bible_id)}/assets/${encodeURIComponent(assetId)}`;
      if (action === "create") {
        await request(`${base}/versions`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_revision: assetBible.revision }),
        });
      } else {
        await request(`${base}/versions/${encodeURIComponent(versionId)}/status`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            expected_revision: assetBible.revision,
            ...(action === "approve" ? { approved: true } : { locked: true }),
          }),
        });
      }
      await loadAssetBible();
    } catch (err) {
      setError(err instanceof Error ? err.message : "資產版本更新失敗");
      if (err instanceof Error && err.message.includes("HTTP 409")) {
        setError("Asset Bible 已被其他操作修改，請重新載入後再試。");
      }
    } finally {
      setSaving(false);
    }
  };

  const uploadReference = async () => {
    if (!assetBible || !uploadAssetId || !uploadFile) {
      setError("請選擇資產及圖片檔案。");
      return;
    }
    const asset = assetBible.assets.find((item) => item.asset_id === uploadAssetId);
    const version = asset?.versions?.find((item) => item.version_id === asset.active_version_id);
    if (!version) { setError("所選資產沒有啟用版本，不能上傳參考圖。"); return; }
    if (version.locked) { setError("此資產版本已鎖定，請先建立新版本再上傳。"); return; }
    if (!["image/jpeg", "image/png", "image/webp"].includes(uploadFile.type)) {
      setError("只支援 JPEG、PNG、WebP 圖片。");
      return;
    }
    if (uploadFile.size > 20 * 1024 * 1024) { setError("圖片不可超過 20 MiB。"); return; }
    setUploadingReference(true);
    setError("");
    try {
      const url = `/api/v1/assets/bibles/${encodeURIComponent(assetBible.bible_id)}/assets/${encodeURIComponent(uploadAssetId)}/versions/${encodeURIComponent(version.version_id)}/references?role=${encodeURIComponent(uploadRole)}${uploadView ? `&view=${encodeURIComponent(uploadView)}` : ""}`;
      await request(url, { method: "POST", headers: { "Content-Type": uploadFile.type }, body: uploadFile });
      setUploadFile(null);
      const input = document.getElementById("asset-reference-file") as HTMLInputElement | null;
      if (input) input.value = "";
      await loadAssetBible();
    } catch (err) {
      setError(err instanceof Error ? err.message : "參考圖上傳失敗");
    } finally {
      setUploadingReference(false);
    }
  };

  const reviewReference = async (
    assetId: string, versionId: string, referenceId: string, approved: boolean,
  ) => {
    if (!assetBible) return;
    const key = `${assetId}:${versionId}:${referenceId}`;
    setReviewingReference(key);
    setError("");
    try {
      await request(
        `/api/v1/assets/bibles/${encodeURIComponent(assetBible.bible_id)}/assets/${encodeURIComponent(assetId)}/versions/${encodeURIComponent(versionId)}/references/${encodeURIComponent(referenceId)}/review`,
        { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ approved }) },
      );
      await loadAssetBible();
    } catch (err) {
      setError(err instanceof Error ? err.message : "參考圖審核失敗");
    } finally {
      setReviewingReference(null);
    }
  };

  const loadWorkspace = async () => {
    if (!seriesId.trim() || !episodeId.trim()) {
      setError("請輸入 Series ID 和 Episode ID。");
      return;
    }
    setBusy(true);
    setError("");
    setFrameUrl("");
    try {
      const base = `/api/v1/celstudio/series/${encodeURIComponent(seriesId.trim())}`;
      const episodeBase = `${base}/episodes/${encodeURIComponent(episodeId.trim())}`;
      const [timelineResponse, catalogueResponse, audioResponse] = await Promise.all([
        request(`${episodeBase}/timeline`),
        request(`${base}/action-catalogue`),
        request(`${episodeBase}/audio`),
      ]);
      const nextTimeline = await timelineResponse.json() as Timeline;
      const nextCatalogue = await catalogueResponse.json() as Catalogue;
      const audioPayload = await audioResponse.json() as { audio_project: AudioProject; revision: number };
      const nextAudio = { ...audioPayload.audio_project, revision: audioPayload.revision };
      setTimeline(nextTimeline);
      setPlayheadSeconds(0);
      setIsPlaying(false);
      setCatalogue(nextCatalogue);
      setAudioProject(nextAudio);
      setSelectedAudioTrack(nextAudio.tracks?.[0]?.track_id ?? "");
      setSelectedShot(String(nextTimeline.shots?.[0]?.id ?? ""));
      setConnected(true);
    } catch (err) {
      setTimeline(null);
      setCatalogue(null);
      setAudioProject(null);
      setConnected(false);
      setError(err instanceof Error ? err.message : "載入失敗");
    } finally {
      setBusy(false);
    }
  };

  const audioEndpoint = () => `/api/v1/celstudio/series/${encodeURIComponent(seriesId.trim())}/episodes/${encodeURIComponent(episodeId.trim())}/audio`;

  const applyAudioOperations = async (operations: Array<Record<string, unknown>>) => {
    if (!audioProject) return;
    if (isPlaying) {
      stopScheduledAudio();
      audioClockRef.current = null;
      setIsPlaying(false);
    }
    setAudioBusy(true);
    setError("");
    try {
      const response = await request(audioEndpoint(), {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_revision: audioProject.revision, operations }),
      });
      const saved = await response.json() as { audio_project: AudioProject; revision: number };
      const next = { ...saved.audio_project, revision: saved.revision };
      setAudioProject(next);
      const remainingClipIds = new Set(next.tracks.flatMap((track) => track.clips.map((clip) => clip.clip_id)));
      setSelectedAudioClipIds((current) => current.filter((clipId) => remainingClipIds.has(clipId)));
      setSelectedAudioTrack((current) => next.tracks.some((track) => track.track_id === current)
        ? current : next.tracks[0]?.track_id ?? "");
    } catch (err) {
      setError(err instanceof Error && err.message.includes("HTTP 409")
        ? "音訊工程已被其他操作修改，請重新載入 Episode 後再編輯。"
        : err instanceof Error ? err.message : "音訊時間軸修改失敗");
    } finally {
      setAudioBusy(false);
    }
  };

  const restoreAudioHistory = async (direction: "undo" | "redo") => {
    if (!audioProject) return;
    if (isPlaying) {
      stopScheduledAudio();
      audioClockRef.current = null;
      setIsPlaying(false);
    }
    setAudioHistoryBusy(true);
    setError("");
    try {
      const response = await request(`${audioEndpoint()}/history/${direction}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_revision: audioProject.revision }),
      });
      const saved = await response.json() as { audio_project: AudioProject; revision: number };
      setAudioProject({ ...saved.audio_project, revision: saved.revision });
    } catch (err) {
      setError(err instanceof Error && err.message.includes("HTTP 409")
        ? "沒有可用的歷史記錄，或工程已被其他操作修改。"
        : err instanceof Error ? err.message : "音訊歷史操作失敗");
    } finally {
      setAudioHistoryBusy(false);
    }
  };

  const finishAudioDrag = (event: PointerEvent<HTMLDivElement>) => {
    const drag = audioDragRef.current;
    audioDragRef.current = null;
    if (!drag) return;
    const deltaSeconds = (event.clientX - drag.startX) / audioZoom;
    const deltaFrames = Math.round(deltaSeconds * projectFps);
    if (!audioProject) return;
    const samplesForFrames = (frames: number) => Math.round(frames * audioProject.sample_rate / projectFps);
    const clipDurationFrames = Math.max(1, Math.round(
      ((drag.sourceOut ?? drag.mediaTotal ?? (drag.sourceIn + audioProject.sample_rate)) - drag.sourceIn)
      / audioProject.sample_rate * projectFps,
    ));
    const snapFrame = (candidate: number) => {
      const tolerance = Math.max(1, Math.round(8 / audioZoom * projectFps));
      let best = Math.max(0, candidate);
      let distance = tolerance + 1;
      for (const track of audioProject.tracks) for (const clip of track.clips) {
        if (clip.clip_id === drag.clipId) continue;
        const endSample = clip.source_out_sample ?? audioWaveforms[clip.clip_id]?.total_samples;
        const duration = endSample === undefined
          ? projectFps
          : Math.max(1, Math.round((endSample - clip.source_in_sample) / audioProject.sample_rate * projectFps));
        for (const edge of [clip.start_frame, clip.start_frame + duration, 0]) {
          const nextDistance = Math.abs(edge - candidate);
          if (nextDistance <= tolerance && nextDistance < distance) {
            best = edge;
            distance = nextDistance;
          }
        }
      }
      return best;
    };
    if (drag.mode === "move") {
      const nextStart = snapFrame(drag.startFrame + deltaFrames);
      if (nextStart === drag.startFrame) return;
      void applyAudioOperations([{
        type: "move_clip", track_id: drag.trackId, clip_id: drag.clipId,
        start_frame: nextStart,
      }]);
      return;
    }
    if (Math.abs(deltaSeconds) < 1 / audioProject.sample_rate) return;
    if (drag.mode === "trim-start") {
      const nextStart = snapFrame(Math.max(0, drag.startFrame + deltaFrames));
      const snappedDelta = nextStart - drag.startFrame;
      const nextSourceIn = Math.max(0, drag.sourceIn + samplesForFrames(snappedDelta));
      if (drag.sourceOut !== null && nextSourceIn >= drag.sourceOut) return;
      if (nextSourceIn === drag.sourceIn && nextStart === drag.startFrame) return;
      void applyAudioOperations([{
        type: "trim_clip", track_id: drag.trackId, clip_id: drag.clipId,
        source_in_sample: nextSourceIn, start_frame: nextStart,
      }]);
      return;
    }
    if (drag.sourceOut === null || drag.mediaTotal === null) {
      setError("波形資料尚未載入，暫時無法裁切片段尾端。");
      return;
    }
    const currentEndFrame = drag.startFrame + clipDurationFrames;
    const nextEndFrame = Math.max(drag.startFrame + 1, snapFrame(currentEndFrame + deltaFrames));
    const nextSourceOut = Math.min(
      drag.mediaTotal,
      Math.max(drag.sourceIn + 1, drag.sourceIn + samplesForFrames(nextEndFrame - drag.startFrame)),
    );
    if (nextSourceOut === drag.sourceOut) return;
    void applyAudioOperations([{
      type: "trim_clip", track_id: drag.trackId, clip_id: drag.clipId,
      source_out_sample: nextSourceOut,
    }]);
  };

  const uploadAudioMedia = async () => {
    if (!audioFile) { setError("請先選擇音訊檔案。"); return; }
    setAudioBusy(true);
    setError("");
    try {
      const response = await request(`${audioEndpoint()}/media`, {
        method: "POST",
        headers: { "Content-Type": audioFile.type || "application/octet-stream" },
        body: audioFile,
      });
      const result = await response.json() as { media: { path: string } };
      setAudioMediaPath(result.media.path);
      setAudioFile(null);
      const input = document.getElementById("audio-media-file") as HTMLInputElement | null;
      if (input) input.value = "";
    } catch (err) {
      setError(err instanceof Error ? err.message : "音訊素材匯入失敗");
    } finally {
      setAudioBusy(false);
    }
  };


  const stopScheduledAudio = () => {
    for (const source of audioSourcesRef.current) {
      try { source.stop(); } catch { /* source may already have ended */ }
      try { source.disconnect(); } catch { /* already disconnected */ }
    }
    audioSourcesRef.current = [];
  };

  const toggleAudioPlayback = async () => {
    if (isPlaying) {
      const context = audioContextRef.current;
      if (context && audioClockRef.current) {
        const elapsed = Math.max(0, context.currentTime - audioClockRef.current.startedAt);
        setPlayheadSeconds(audioClockRef.current.offset + elapsed);
      }
      stopScheduledAudio();
      audioClockRef.current = null;
      setIsPlaying(false);
      return;
    }
    if (!audioProject || !timeline) return;
    const context = audioContextRef.current ?? new AudioContext();
    audioContextRef.current = context;
    await context.resume();
    const duration = Math.max(0, Number(timeline.duration ?? shots.reduce((sum, shot) => sum + Math.max(0, Number(shot.duration ?? 0)), 0)));
    const offset = Math.max(0, Math.min(duration, playheadSeconds));
    if (offset >= duration) { setPlayheadSeconds(0); return; }

    const clips = audioProject.tracks.flatMap((track) =>
      track.muted ? [] : track.clips.map((clip) => ({ track, clip })),
    );
    const paths = [...new Set(clips.map(({ clip }) => clip.path))];
    let decodedBytes = 0;
    for (const path of paths) {
      if (audioBuffersRef.current.has(path)) continue;
      const query = new URLSearchParams({ media_path: path });
      const response = await request(`${audioEndpoint()}/media?${query}`);
      const blob = await response.blob();
      decodedBytes += blob.size;
      if (decodedBytes > 250 * 1024 * 1024) {
        throw new Error("本次播放所需的新音訊素材超過 250 MiB，請分段播放以控制記憶體使用。");
      }
      const buffer = await context.decodeAudioData(await blob.arrayBuffer());
      audioBuffersRef.current.set(path, buffer);
    }

    stopScheduledAudio();
    const startAt = context.currentTime + 0.05;
    audioClockRef.current = { startedAt: startAt, offset };
    for (const { track, clip } of clips) {
      const buffer = audioBuffersRef.current.get(clip.path);
      if (!buffer) continue;
      const clipStart = clip.start_frame / projectFps;
      // Imported assets are normalized to the project's sample rate. Use that
      // clock for source sample indices: decodeAudioData may resample the buffer
      // to the output device's AudioContext rate.
      const projectSampleRate = audioProject.sample_rate;
      const sourceIn = clip.source_in_sample / projectSampleRate;
      const sourceEnd = Math.min(buffer.duration, (clip.source_out_sample ?? Math.round(buffer.duration * projectSampleRate)) / projectSampleRate);
      const elapsedInClip = Math.max(0, offset - clipStart);
      const sourceOffset = sourceIn + elapsedInClip;
      const remaining = sourceEnd - sourceOffset;
      if (remaining <= 0 || clipStart + (sourceEnd - sourceIn) <= offset) continue;
      const when = startAt + Math.max(0, clipStart - offset);
      const source = context.createBufferSource();
      source.buffer = buffer;
      const gain = context.createGain();
      const pan = context.createStereoPanner();
      const linearGain = Math.pow(10, (track.gain_db + clip.gain_db) / 20);
      const clipDuration = remaining;
      const fadeIn = Math.max(0, clip.fade_in_frames / projectFps);
      const fadeOut = Math.max(0, clip.fade_out_frames / projectFps);
      const localOffset = elapsedInClip;
      const remainingFadeIn = Math.max(0, fadeIn - localOffset);
      gain.gain.setValueAtTime(remainingFadeIn > 0 ? 0 : linearGain, when);
      if (remainingFadeIn > 0) gain.gain.linearRampToValueAtTime(linearGain, when + Math.min(remainingFadeIn, clipDuration));
      if (fadeOut > 0 && clipDuration > fadeOut) {
        gain.gain.setValueAtTime(linearGain, when + clipDuration - fadeOut);
        gain.gain.linearRampToValueAtTime(0, when + clipDuration);
      }
      pan.pan.setValueAtTime(Math.max(-1, Math.min(1, clip.pan)), when);
      source.connect(gain);
      gain.connect(pan);
      pan.connect(context.destination);
      source.start(when, sourceOffset, clipDuration);
      audioSourcesRef.current.push(source);
    }
    setIsPlaying(true);
  };

  const addAudioTrack = async () => {
    await applyAudioOperations([{ type: "add_track" }]);
  };

  const addAudioClip = async () => {
    if (!selectedAudioTrack || !audioMediaPath) {
      setError("請先匯入音訊素材並選擇音軌。");
      return;
    }
    await applyAudioOperations([{
      type: "add_clip", track_id: selectedAudioTrack, path: audioMediaPath,
      start_frame: Math.max(0, Math.floor(Number(audioStartFrame) || 0)),
    }]);
  };

  const moveAudioClip = (trackId: string, clip: AudioClip, direction: number) =>
    applyAudioOperations([{
      type: "move_clip", track_id: trackId, clip_id: clip.clip_id,
      start_frame: Math.max(0, clip.start_frame + direction * projectFps),
    }]);

  const applyAudioSelection = (action: "move-back" | "move-forward" | "delete" | "gain-down" | "gain-up") => {
    if (!audioProject || selectedAudioClipIds.length === 0) return;
    const selected = new Set(selectedAudioClipIds);
    const operations: Array<Record<string, unknown>> = [];
    for (const track of audioProject.tracks) for (const clip of track.clips) {
      if (!selected.has(clip.clip_id)) continue;
      if (action === "delete") {
        operations.push({ type: "remove_clip", track_id: track.track_id, clip_id: clip.clip_id });
      } else if (action === "move-back" || action === "move-forward") {
        const direction = action === "move-back" ? -1 : 1;
        operations.push({
          type: "move_clip", track_id: track.track_id, clip_id: clip.clip_id,
          start_frame: Math.max(0, clip.start_frame + direction * projectFps),
        });
      } else {
        const delta = action === "gain-down" ? -1 : 1;
        operations.push({
          type: "set_clip", track_id: track.track_id, clip_id: clip.clip_id,
          gain_db: Math.max(-96, Math.min(24, clip.gain_db + delta)),
        });
      }
    }
    if (operations.length) void applyAudioOperations(operations);
    if (action === "delete") setSelectedAudioClipIds([]);
  };

  const splitAudioClip = (trackId: string, clip: AudioClip) =>
    applyAudioOperations([{
      type: "split_clip", track_id: trackId, clip_id: clip.clip_id,
      at_frame: clip.start_frame + projectFps,
    }]);

  const trimAudioClipStart = (trackId: string, clip: AudioClip) => {
    const end = clip.source_out_sample ?? audioWaveforms[clip.clip_id]?.total_samples;
    const next = clip.source_in_sample + (audioProject?.sample_rate ?? 48000);
    if (end === undefined || next >= end) {
      setError("素材長度不足，無法再向前裁切一秒。");
      return;
    }
    void applyAudioOperations([{
      type: "trim_clip", track_id: trackId, clip_id: clip.clip_id,
      source_in_sample: next,
      start_frame: clip.start_frame + projectFps,
    }]);
  };

  const trimAudioClipEnd = (trackId: string, clip: AudioClip) => {
    const end = clip.source_out_sample ?? audioWaveforms[clip.clip_id]?.total_samples;
    if (end === undefined || end - (audioProject?.sample_rate ?? 48000) <= clip.source_in_sample) {
      setError("素材長度不足，無法再向後裁切一秒。");
      return;
    }
    void applyAudioOperations([{
      type: "trim_clip", track_id: trackId, clip_id: clip.clip_id,
      source_out_sample: end - (audioProject?.sample_rate ?? 48000),
    }]);
  };

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      if (!audioProject || !seriesId || !episodeId) {
        setAudioWaveforms({});
        return;
      }
      const entries = audioProject.tracks.flatMap((track) =>
        track.clips.map((clip) => ({ clipId: clip.clip_id, path: clip.path })),
      );
      const result: Record<string, AudioWaveform> = {};
      await Promise.all(entries.map(async ({ clipId, path }) => {
        try {
          const query = new URLSearchParams({ media_path: path, buckets: "72" });
          const response = await request(`${audioEndpoint()}/waveform?${query}`);
          result[clipId] = await response.json() as AudioWaveform;
        } catch { /* missing or unsupported media remains editable without waveform */ }
      }));
      if (!cancelled) setAudioWaveforms(result);
    };
    void load();
    return () => { cancelled = true; };
  }, [audioProject, seriesId, episodeId, token]);

  useEffect(() => {
    if (!isPlaying || !timeline) return;
    const duration = Math.max(0, Number(timeline.duration ?? timeline.shots?.reduce((sum, shot) => sum + Math.max(0, Number(shot.duration ?? 0)), 0) ?? 0));
    let frameRequest = 0;
    const tick = () => {
      const context = audioContextRef.current;
      const clock = audioClockRef.current;
      if (!context || !clock) return;
      const next = Math.min(duration, clock.offset + Math.max(0, context.currentTime - clock.startedAt));
      setPlayheadSeconds(next);
      if (next >= duration) {
        stopScheduledAudio();
        audioClockRef.current = null;
        setIsPlaying(false);
        return;
      }
      frameRequest = window.requestAnimationFrame(tick);
    };
    frameRequest = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frameRequest);
  }, [isPlaying, timeline?.duration]);

  const shots = timeline?.shots ?? [];
  const projectFps = audioProject && audioProject.fps_num > 0 && audioProject.fps_den > 0
    ? audioProject.fps_num / audioProject.fps_den
    : timeline?.fps ?? 24;
  const seekPlayhead = (seconds: number) => {
    const duration = Math.max(0, Number(timeline?.duration ?? shots.reduce((sum, shot) => sum + Math.max(0, Number(shot.duration ?? 0)), 0)));
    stopScheduledAudio();
    audioClockRef.current = null;
    setIsPlaying(false);
    setPlayheadSeconds(Math.max(0, Math.min(duration, seconds)));
  };
  const seekFromTimelinePointer = (event: PointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement).closest("button, .audio-clip")) return;
    const container = event.currentTarget;
    const bounds = container.getBoundingClientRect();
    const scroll = container.scrollLeft;
    const seconds = Math.max(0, (event.clientX - bounds.left + scroll) / audioZoom);
    seekPlayhead(seconds);
  };
  const playbackPosition = useMemo(() => {
    let offset = 0;
    for (const shot of shots) {
      const duration = Math.max(0, Number(shot.duration ?? 0));
      if (playheadSeconds < offset + duration || shot === shots[shots.length - 1]) {
        return { shotId: String(shot.id ?? ""), localTime: Math.max(0, playheadSeconds - offset) };
      }
      offset += duration;
    }
    return { shotId: selectedShot, localTime: Number(previewTime) || 0 };
  }, [shots, playheadSeconds, selectedShot, previewTime]);

  useEffect(() => {
    let cancelled = false;
    let objectUrl = "";
    const loadFrame = async () => {
      if (isPlaying) {
        const now = Date.now();
        if (now - lastFrameRequestRef.current < 200) return;
        lastFrameRequestRef.current = now;
      }
      setFrameUrl("");
      if (!seriesId || !episodeId || !playbackPosition.shotId) return;
      try {
        const base = `/api/v1/celstudio/series/${encodeURIComponent(seriesId.trim())}`;
        const query = new URLSearchParams({ t: String(playbackPosition.localTime), width: "1280" });
        const response = await request(
          `${base}/episodes/${encodeURIComponent(episodeId.trim())}/shots/${encodeURIComponent(playbackPosition.shotId)}/frame?${query}`,
        );
        const blob = await response.blob();
        objectUrl = URL.createObjectURL(blob);
        if (cancelled) URL.revokeObjectURL(objectUrl);
        else setFrameUrl(objectUrl);
      } catch (err) {
        if (!cancelled) {
          setFrameUrl("");
          setError(err instanceof Error ? err.message : "Stage 預覽載入失敗");
        }
      }
    };
    void loadFrame();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [seriesId, episodeId, playbackPosition.shotId, playbackPosition.localTime, token, isPlaying]);

  const selected = shots.find((shot) => String(shot.id ?? "") === selectedShot);
  const verbOptions = catalogue?.verbs?.[verbGroup] ?? [];
  const selectedVerb = verbOptions.find((verb) => verb.name === verbName);
  const targetOptions = verbGroup === "actor"
    ? (selected?.actors ?? []).map((item) => String(item.id ?? "")).filter(Boolean)
    : verbGroup === "prop"
      ? (selected?.props ?? []).map((item) => String(item.id ?? "")).filter(Boolean)
      : ["shot"];

  useEffect(() => {
    setDurationDraft(selected ? String(selected.duration ?? 0) : "");
    setActionTarget(verbGroup === "shot" ? "shot" : targetOptions[0] ?? "");
    setEditingActionIndex(null);
    setRawActionMode(false);
    setRawActionDraft("");
  }, [selectedShot, selected?.duration]);

  useEffect(() => {
    const options = catalogue?.verbs?.[verbGroup] ?? [];
    if (!options.some((verb) => verb.name === verbName)) {
      const first = options[0];
      setVerbName(first?.name ?? "");
      setParameterDrafts(Object.fromEntries((first?.params ?? []).map((param) => [
        param.name, param.default === undefined ? "" : JSON.stringify(param.default),
      ])));
    }
  }, [catalogue, verbGroup]);

  const patchTimeline = async (operations: Array<Record<string, unknown>>): Promise<boolean> => {
    if (!timeline || !seriesId.trim() || !episodeId.trim()) {
      setError("請先連接並載入 Episode。");
      return false;
    }
    setSaving(true);
    setError("");
    try {
      const base = `/api/v1/celstudio/series/${encodeURIComponent(seriesId.trim())}`;
      const response = await request(
        `${base}/episodes/${encodeURIComponent(episodeId.trim())}/timeline`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_revision: timeline.revision, operations }),
        },
      );
      const updated = await response.json() as Timeline;
      setTimeline(updated);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "儲存失敗");
      if (err instanceof Error && err.message.includes("HTTP 409")) {
        setError("Episode 已被其他操作修改（revision conflict）。請重新載入後再編輯。");
      }
      return false;
    } finally {
      setSaving(false);
    }
  };

  const saveDuration = () => {
    const value = Number(durationDraft);
    if (!Number.isFinite(value) || value < 0.05 || value > 3600) {
      setError("鏡頭時長必須介於 0.05 到 3600 秒。");
      return;
    }
    if (selectedShot) void patchTimeline([{ type: "set_shot_duration", shot_id: selectedShot, duration: value }]);
  };

  const selectVerb = (name: string) => {
    setVerbName(name);
    const definition = verbOptions.find((verb) => verb.name === name);
    setParameterDrafts(Object.fromEntries((definition?.params ?? []).map((param) => [
      param.name, param.default === undefined ? "" : JSON.stringify(param.default),
    ])));
    setEditingActionIndex(null);
    setRawActionMode(false);
    setRawActionDraft("");
  };

  const editAction = (index: number, action: Record<string, unknown>) => {
    const group = Object.entries(catalogue?.verbs ?? {}).find(([, definitions]) =>
      definitions.some((definition) => definition.name === action.do))?.[0];
    setEditingActionIndex(index);
    if (!group) {
      // CelStudio scripts may contain native shot effects and legacy verbs that
      // are intentionally absent from the actor/prop/shot catalogue. Preserve
      // their exact payload instead of forcing them into an unrelated verb form.
      setRawActionMode(true);
      setRawActionDraft(JSON.stringify(action, null, 2));
      return;
    }
    setRawActionMode(false);
    setRawActionDraft("");
    setVerbGroup(group);
    setVerbName(String(action.do ?? ""));
    setActionTarget(String(action.on ?? ""));
    setParameterDrafts(Object.fromEntries(Object.entries(action)
      .filter(([key]) => key !== "on" && key !== "do")
      .map(([key, value]) => [key, JSON.stringify(value)])));
  };

  const saveAction = async () => {
    if (rawActionMode) {
      try {
        const action = JSON.parse(rawActionDraft) as Record<string, unknown>;
        if (!action || Array.isArray(action) || typeof action !== "object"
            || typeof action.on !== "string" || typeof action.do !== "string") {
          throw new Error("動作必須是包含字串 on 和 do 的 JSON 物件。");
        }
        if (!selectedShot) throw new Error("請先選擇鏡頭。");
        if (editingActionIndex === null) throw new Error("原生動作編輯缺少 action index。");
        const saved = await patchTimeline([{ type: "update_action", shot_id: selectedShot, index: editingActionIndex, action }]);
        if (saved) {
          setEditingActionIndex(null);
          setRawActionMode(false);
          setRawActionDraft("");
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "原生動作 JSON 無效");
      }
      return;
    }
    if (!selectedShot || !selectedVerb || !actionTarget.trim()) {
      setError("請選擇動作、目標人物／道具或 shot。");
      return;
    }
    const original = editingActionIndex === null ? {} : selected?.actions?.[editingActionIndex] ?? {};
    const action: Record<string, unknown> = { ...original, on: actionTarget.trim(), do: verbName };
    for (const param of selectedVerb.params ?? []) {
      const raw = parameterDrafts[param.name]?.trim() ?? "";
      if (!raw) {
        if (param.required) {
          setError(`必要參數「${param.name}」不可留空。`);
          return;
        }
        if (param.default !== undefined) action[param.name] = param.default;
        else delete action[param.name];
        continue;
      }
      try { action[param.name] = JSON.parse(raw); }
      catch { action[param.name] = raw; }
    }
    const operation = editingActionIndex === null
      ? { type: "add_action", shot_id: selectedShot, action }
      : { type: "update_action", shot_id: selectedShot, index: editingActionIndex, action };
    const saved = await patchTimeline([operation]);
    if (saved) {
      setEditingActionIndex(null);
      setRawActionMode(false);
      setRawActionDraft("");
    }
  };

  const removeAction = (index: number) => {
    if (selectedShot) void patchTimeline([{ type: "remove_action", shot_id: selectedShot, index }]);
  };

  const moveSelectedShot = (direction: -1 | 1) => {
    const index = shots.findIndex((shot) => String(shot.id ?? "") === selectedShot);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= shots.length) return;
    const ids = shots.map((shot) => String(shot.id ?? ""));
    [ids[index], ids[target]] = [ids[target], ids[index]];
    void patchTimeline([{ type: "reorder_shots", shot_ids: ids }]);
  };
  const verbs = catalogue?.verbs ?? {};
  const catalogueVerbGroups = Object.entries(verbs);

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand-mark">C</span><div><strong>CineStage</strong><small>DIRECTOR WORKSPACE</small></div></div>
        <div className="topbar-right"><span className={connected ? "status online" : "status"}>{connected ? "NATIVE LINKED" : "NOT CONNECTED"}</span><span className="version">PREVIEW 0.1</span></div>
      </header>

      <section className="workspace">
        <aside className="sidebar">
          <div className="side-heading">WORKSPACE</div>
          <div className="nav-item active"><span>▦</span> Director</div>
          <div className="nav-item muted"><span>◈</span> Asset Bible</div>
          <div className="nav-item muted"><span>◫</span> Generation Queue</div>
          <div className="nav-item muted"><span>▤</span> Editorial</div>
          <div className="sidebar-bottom"><div className="side-heading">NATIVE ENGINE</div><p>CelStudio runtime</p><span className="engine-state">● API connection on demand</span></div>
        </aside>

        <section className="main-panel">
          <div className="page-heading"><div><div className="eyebrow">FILM PRODUCTION / DIRECTOR</div><h1>導演工作台</h1><p>以 CelStudio 原生 Project、Episode 和 Stage 作為創作基礎。</p></div><div className="heading-chip">CELSTUDIO NATIVE</div></div>

          <section className="connection panel-card">
            <div className="panel-title"><div><span className="step">01</span><strong>連接製作專案</strong></div><span className="subtle">API: /api/v1/celstudio/series</span></div>
            <div className="connection-fields">
              <label>Series ID<input value={seriesId} onChange={(e) => setSeriesId(e.target.value)} placeholder="例如：my-series" /></label>
              <label>Episode ID<input value={episodeId} onChange={(e) => setEpisodeId(e.target.value)} placeholder="例如：episode-01" /></label>
              <label className="token-field">Access token<input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder="由你的登入系統提供；不會儲存" autoComplete="off" /></label>
              <button className="primary-button" onClick={() => void loadWorkspace()} disabled={busy}>{busy ? "載入中…" : "載入 Episode ↗"}</button>
            </div>
            {error && <div className="error-banner" role="alert">{error}</div>}
          </section>

          <section className="panel-card asset-bible-panel">
            <div className="panel-title"><div><span className="step">ASSET</span><strong>Asset Bible 身份庫</strong></div><span className="subtle">{assetBible ? `REVISION ${assetBible.revision}` : "READ-ONLY INVENTORY"}</span></div>
            <div className="asset-bible-load">
              <label>Asset Bible ID<input value={bibleId} onChange={(e) => setBibleId(e.target.value)} placeholder="輸入已配置的 bible_id" /></label>
              <button className="small-button" onClick={() => void loadAssetBible()} disabled={bibleLoading}>{bibleLoading ? "載入中…" : "載入身份庫"}</button>
            </div>
            {assetBible ? <>
              <div className="reference-upload">
                <div className="form-heading">新增參考圖</div>
                <div className="reference-upload-grid">
                  <label>資產<select value={uploadAssetId} onChange={(e) => setUploadAssetId(e.target.value)}>
                    <option value="">選擇角色／場景／道具</option>
                    {assetBible.assets.map((asset) => <option key={asset.asset_id} value={asset.asset_id}>{asset.canonical_name} · {asset.kind}</option>)}
                  </select></label>
                  <label>參考類型<select value={uploadRole} onChange={(e) => setUploadRole(e.target.value)}>
                    {["identity","front","profile","back","expression","wardrobe","environment","prop","style","detail"].map((role) => <option key={role} value={role}>{role}</option>)}
                  </select></label>
                  <label>視角／備註<input value={uploadView} onChange={(e) => setUploadView(e.target.value)} placeholder="例如：正面全身、左側面" /></label>
                  <label>圖片檔案<input id="asset-reference-file" type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)} /></label>
                  <button className="primary-button" onClick={() => void uploadReference()} disabled={uploadingReference || !uploadFile}>{uploadingReference ? "上傳中…" : "上傳參考圖"}</button>
                </div>
                <small>僅支援 JPEG、PNG、WebP，最大 20 MiB；新上傳圖片預設未審核。</small>
              </div>
              <div className="asset-summary"><strong>{assetBible.assets.length} assets</strong><span>{assetBible.relationships?.length ?? 0} relationships</span><span>Project: {assetBible.project_id}</span></div>
              <div className="generation-snapshot">
                <div><strong>生成資產快照</strong><small>{generationSnapshot ? `BIBLE REVISION ${generationSnapshot.bible_revision} · ${generationSnapshot.snapshot.assets.length} ASSETS` : "需所有活動版本已批准，且連續性鎖定已完成"}</small>
                  {generationSnapshot && <code title={generationSnapshot.snapshot_sha256}>{generationSnapshot.snapshot_sha256}</code>}
                </div>
                <button className="small-button" disabled={snapshotLoading} onClick={() => void loadGenerationSnapshot()}>{snapshotLoading ? "檢查中…" : "建立生成快照"}</button>
              </div>
              <div className="asset-grid">
                {assetBible.assets.map((asset) => {
                  const active = asset.versions?.find((version) => version.version_id === asset.active_version_id);
                  const references = active?.reference_images ?? [];
                  const approved = references.filter((reference) => reference.approved).length;
                  return <article className="asset-card" key={asset.asset_id}>
                    <div className="asset-card-top"><span>{asset.kind.toUpperCase()}</span><span>{active?.approved ? "VERSION APPROVED" : "NOT APPROVED"}</span></div>
                    <strong>{asset.canonical_name}</strong>
                    <small>{asset.entity_id} · {active ? `v${active.version_number}` : "NO ACTIVE VERSION"}</small>
                    <p>{asset.description || active?.description || "尚無描述"}</p>
                    <div className="asset-card-bottom"><span>{references.length} references</span><span>{approved} approved</span><span>{active?.locked ? "LOCKED" : "UNLOCKED"}</span></div>
                    <div className="asset-version-actions">
                      <span>{active?.source_version_id ? `FROM ${active.source_version_id}` : "VERSION ROOT"}</span>
                      <button className="small-button" disabled={saving} onClick={() => void mutateAssetVersion(asset.asset_id, active?.version_id ?? "", "create")}>建立新版本</button>
                      {active && !active.approved && <button className="small-button" disabled={saving} onClick={() => void mutateAssetVersion(asset.asset_id, active.version_id, "approve")}>批准版本</button>}
                      {active?.approved && !active.locked && <button className="small-button" disabled={saving} onClick={() => void mutateAssetVersion(asset.asset_id, active.version_id, "lock")}>鎖定版本</button>}
                    </div>
                    {references.length > 0 && <div className="reference-review-list">
                      {references.map((reference) => {
                        const key = `${asset.asset_id}:${active?.version_id ?? ""}:${reference.reference_id}`;
                        return <div className="reference-review-row" key={reference.reference_id}>
                          <div className="reference-thumb">{referencePreviews[reference.reference_id] ? <img src={referencePreviews[reference.reference_id]} alt={reference.role + " reference"} /> : <span>NO PREVIEW</span>}</div>
                          <div><strong>{reference.role.toUpperCase()}</strong><small>{reference.view || reference.reference_id}</small></div>
                          <span className={reference.approved ? "review-state approved" : "review-state"}>{reference.approved ? "APPROVED" : "PENDING"}</span>
                          <button className="review-button" disabled={reviewingReference !== null} onClick={() => void reviewReference(asset.asset_id, active!.version_id, reference.reference_id, !reference.approved)}>
                            {reviewingReference === key ? "…" : reference.approved ? "撤銷" : "審核通過"}
                          </button>
                        </div>;
                      })}
                    </div>}
                  </article>;
                })}
              </div>
              {!assetBible.assets.length && <div className="empty-shots">這個 Asset Bible 尚未建立資產。</div>}
            </> : <div className="empty-shots">載入 Asset Bible 後，檢視角色、場景、道具、版本及參考圖審核狀態。此面板目前為唯讀，不會修改資產。</div>}
          </section>

          <section className="panel-card first-frame-review-panel">
            <div className="panel-title"><div><span className="step">AI FRAME</span><strong>首幀合成審核與影片交接</strong></div><span className="subtle">HUMAN APPROVAL GATE</span></div>
            {assetBible && <div className="first-frame-create">
              <div className="first-frame-create-heading"><strong>從已批准的 Asset Bible 參考圖建立首幀</strong><small>目前鏡頭：{selectedShot || "請先在時間線選擇鏡頭"} · 僅列出已批准版本及參考圖</small></div>
              <div className="first-frame-reference-picker">
                {assetBible.assets.flatMap((asset) => {
                  const version = asset.versions?.find((item) => item.version_id === asset.active_version_id);
                  if (!version?.approved) return [];
                  return (version.reference_images ?? []).filter((reference) => reference.approved).map((reference) => (
                    <label className="first-frame-reference-option" key={reference.reference_id}>
                      <input type="checkbox" checked={firstFrameSelectedRefs.includes(reference.reference_id)}
                        onChange={(event) => setFirstFrameSelectedRefs((current) => event.target.checked
                          ? [...current, reference.reference_id] : current.filter((id) => id !== reference.reference_id))} />
                      {referencePreviews[reference.reference_id] && <img src={referencePreviews[reference.reference_id]} alt="" />}
                      <span><strong>{asset.canonical_name}</strong><small>{asset.kind} · {reference.role} · v{version.version_number}</small></span>
                    </label>
                  ));
                })}
              </div>
              <label className="first-frame-instruction">構圖要求<textarea value={firstFrameInstruction} onChange={(event) => setFirstFrameInstruction(event.target.value)} /></label>
              <div className="first-frame-constraints">
                <label>必須鎖定（每行一項）<textarea value={firstFrameLockedFacts} onChange={(event) => setFirstFrameLockedFacts(event.target.value)} /></label>
                <label>禁止改變（每行一項）<textarea value={firstFrameForbidden} onChange={(event) => setFirstFrameForbidden(event.target.value)} /></label>
              </div>
              <button className="primary-button" onClick={() => void createFirstFrameReview()} disabled={firstFrameBusy || firstFrameSelectedRefs.length < 2 || !selectedShot}>
                {firstFrameBusy ? "提交合成任務…" : "建立首幀合成審核"}
              </button>
            </div>}
            <div className="first-frame-load">
              <label>Review ID<input value={firstFrameReviewId} onChange={(e) => setFirstFrameReviewId(e.target.value)} placeholder="貼上已建立的 review_id" /></label>
              <button className="small-button" onClick={() => void loadFirstFrameReview()} disabled={firstFrameBusy}>{firstFrameBusy ? "處理中…" : "載入首幀審核"}</button>
            </div>
            {firstFrameReview ? <>
              <div className="first-frame-meta">
                <span>PROJECT <strong>{firstFrameReview.project_id}</strong></span>
                <span>EPISODE <strong>{firstFrameReview.episode_id}</strong></span>
                <span>SHOT <strong>{firstFrameReview.shot_id}</strong></span>
                <span>STATUS <strong className={firstFrameReview.status === "approved" ? "approved-text" : "pending-text"}>{firstFrameReview.status.toUpperCase()}</strong></span>
              </div>
              <div className="first-frame-preview">
                <img src={firstFrameReview.artifact.uri} alt="Composed first-frame preview" />
                <div><strong>{firstFrameReview.artifact.width} × {firstFrameReview.artifact.height}</strong><small>{firstFrameReview.artifact.mime_type} · {firstFrameReview.artifact.renderer_id} · workflow {firstFrameReview.artifact.workflow_version}</small><code>{firstFrameReview.artifact.content_sha256}</code></div>
              </div>
              <div className="first-frame-facts">
                <div><strong>構圖指令</strong><p>{firstFrameReview.composition_instruction}</p></div>
                <div><strong>必須鎖定</strong><p>{firstFrameReview.locked_facts?.join("；") || "—"}</p></div>
                <div><strong>禁止變更</strong><p>{firstFrameReview.forbidden_changes?.join("；") || "—"}</p></div>
              </div>
              <div className="first-frame-sources"><strong>來源參考圖（版本與雜湊已由後端固定）</strong><small>{firstFrameReview.source_reference_ids.map((id, index) => `${id} · ${firstFrameReview.source_reference_hashes[index]}`).join("\n")}</small></div>
              {firstFrameReview.status === "pending_review" && <button className="primary-button" onClick={() => void approveFirstFrameReview()} disabled={firstFrameBusy}>批准此首幀</button>}
              {firstFrameReview.status === "approved" && <>
                <div className="first-frame-plan">
                  <div className="first-frame-load">
                    <label>已批准的本鏡頭 Director Revision
                      <select value={firstFrameRevisionId} onChange={(e) => setFirstFrameRevisionId(e.target.value)}>
                        <option value="">選擇 revision…</option>
                        {firstFrameRevisions.map((revision) => <option key={revision.revision_id} value={revision.revision_id}>
                          {revision.status.toUpperCase()} · {new Date(revision.created_at).toLocaleString()} · {revision.revision_id.slice(0, 8)}
                        </option>)}
                      </select>
                    </label>
                    <button className="small-button" onClick={() => void loadFirstFrameRevisions()} disabled={firstFrameBusy || firstFrameRevisionsLoading}>
                      {firstFrameRevisionsLoading ? "載入中…" : "載入此鏡頭已批准版本"}
                    </button>
                  </div>
                  {firstFrameRevisionId && <small>已選擇：{firstFrameRevisionId}</small>}
                  {!firstFrameRevisions.length && <small>尚未載入版本，或此專案／鏡頭目前沒有可用的已批准版本。</small>}
                  <div className="first-frame-load">
                    <label>LTX Video Model
                      <select value={firstFrameVideoModel} onChange={(e) => setFirstFrameVideoModel(e.target.value)}>
                        <option value="">選擇已註冊的 LTX 模型…</option>
                        {firstFrameVideoModels.map((item) => <option key={item.model_id} value={`${item.provider_id}/${item.model_id}`}>{item.provider_id} · {item.model_id}</option>)}
                      </select>
                    </label>
                    <button className="small-button" onClick={() => void loadFirstFrameVideoModels()} disabled={firstFrameRevisionsLoading}>
                      {firstFrameRevisionsLoading ? "載入中…" : "載入可用模型"}
                    </button>
                  </div>
                  <button className="primary-button" onClick={() => void compileFirstFrameExecutionPlan()} disabled={firstFrameBusy || !firstFrameRevisionId || !firstFrameVideoModel || !assetBible}>
                    {firstFrameBusy ? "編譯中…" : "從 Director Revision 自動編譯 Execution Plan"}
                  </button>
                  <label>Execution Plan JSON（可檢查，必要時手動調整）<textarea value={firstFramePlan} onChange={(e) => setFirstFramePlan(e.target.value)} placeholder="由已批准的 Director Revision + Asset Bible + Provider 能力自動生成" /></label>
                  <button className="primary-button" onClick={() => void authorizeFirstFrameVideo()} disabled={firstFrameBusy}>驗證並簽發 LTX 影片授權</button>
                </div>
              </>}
              {firstFrameAuthorization && <div className="first-frame-execution">
                <div><strong>伺服器授權已簽發</strong><small>收據只由服務端產生；提交時原樣回傳綁定的 execution plan 與 receipt。</small></div>
                <button className="primary-button" onClick={() => void submitFirstFrameVideoJob()} disabled={firstFrameBusy || !!firstFrameJob}>
                  {firstFrameBusy ? "處理中…" : firstFrameJob ? "任務已提交" : "提交 LTX 影片生成任務"}
                </button>
                {firstFrameJob && <>
                  <div className="first-frame-meta">
                    <span>JOB <strong>{String(firstFrameJob.job_id ?? "—")}</strong></span>
                    <span>STATUS <strong>{String(firstFrameJob.status ?? "—")}</strong></span>
                    <span>PROVIDER <strong>{String(firstFrameJob.provider_id ?? "—")}</strong></span>
                    <span>MODEL <strong>{String(firstFrameJob.model_id ?? "—")}</strong></span>
                    <span>ATTEMPTS <strong>{String(firstFrameJob.attempt_count ?? 0)}</strong></span>
                  </div>
                  {typeof firstFrameJob.error === "string" && firstFrameJob.error && <p className="first-frame-job-error">{firstFrameJob.error}</p>}
                  {firstFrameJob.output && <pre className="first-frame-result">{JSON.stringify(firstFrameJob.output, null, 2)}</pre>}
                  {firstFrameJob.status === "succeeded" && firstFrameVideoUrl && <video className="first-frame-video-preview" controls preload="metadata" src={firstFrameVideoUrl}>瀏覽器不支援影片預覽。</video>}
                  {firstFrameJob.status === "succeeded" && firstFrameJob.output && <div className="first-frame-keyframe-import">
                    <strong>從生成影片擷取關鍵影格</strong>
                    <small>匯入後會成為未批准的 Asset Bible 參考圖，需再次人工審核才能用於生成。</small>
                    <label>目標素材／版本<select value={keyframeAssetVersion} onChange={(e) => setKeyframeAssetVersion(e.target.value)}>
                      <option value="">選擇可編輯的素材版本…</option>
                      {(assetBible?.assets ?? []).flatMap((asset) => (asset.versions ?? []).filter((version) => !version.locked).map((version) => ({ asset, version }))).map(({ asset, version }) => <option key={`${asset.asset_id}/${version.version_id}`} value={`${asset.asset_id}/${version.version_id}`}>{asset.canonical_name} · {asset.kind} · v{version.version_number}</option>)}
                    </select></label>
                    <div className="first-frame-load">
                      <label>擷取時間（秒）<input type="number" min="0" step="0.1" value={keyframeTimestamp} onChange={(e) => setKeyframeTimestamp(e.target.value)} /></label>
                      <label>參考圖用途<select value={keyframeRole} onChange={(e) => setKeyframeRole(e.target.value)}><option value="identity">身份</option><option value="front">正面</option><option value="profile">側面</option><option value="expression">表情</option><option value="wardrobe">服裝</option><option value="environment">場景</option><option value="prop">道具</option><option value="style">風格</option><option value="detail">細節</option></select></label>
                      <label>視角標籤<input value={keyframeView} onChange={(e) => setKeyframeView(e.target.value)} placeholder="例如：近景、側面、夜景" /></label>
                    </div>
                    <button className="primary-button" onClick={() => void importGeneratedVideoKeyframe()} disabled={keyframeBusy || !keyframeAssetVersion || !assetBible}>{keyframeBusy ? "擷取並匯入中…" : "擷取並加入 Asset Bible（待審核）"}</button>
                    {keyframeImportResult && <pre className="first-frame-result">{JSON.stringify(keyframeImportResult, null, 2)}</pre>}
                  </div>}
                  <button className="small-button" onClick={() => void refreshFirstFrameVideoJob()} disabled={firstFrameBusy}>刷新任務狀態</button>
                </>}
              </div>}
              {firstFrameAuthorization && <pre className="first-frame-result">{JSON.stringify(firstFrameAuthorization, null, 2)}</pre>}
            </> : <div className="empty-shots">首幀合成由後端工作流建立；在此貼入 review ID，可查看實際合成圖、來源證據並執行人工批准。批准後可綁定可信 Director revision 簽發影片執行授權。</div>}
          </section>

          <div className="production-grid">
            <section className="panel-card stage-panel">
              <div className="panel-title"><div><span className="step">02</span><strong>原生 Stage 預覽</strong></div><span className="subtle">{timeline ? `${timeline.width ?? "—"} × ${timeline.height ?? "—"} · ${timeline.fps ?? "—"} FPS` : "等待載入"}</span></div>
              <div className="stage-canvas">
                {frameUrl ? <img src={frameUrl} alt={`CelStudio Stage preview for ${selectedShot}`} /> : <div className="stage-empty"><div className="stage-icon">▣</div><strong>Stage Preview</strong><span>載入 Episode 後顯示 CelStudio 原生渲染畫面</span></div>}
              </div>
              <div className="stage-controls">
                <div className="selected-shot"><small>SELECTED SHOT</small><strong>{selectedShot || "—"}</strong></div>
                <label>時間 (秒)<input type="number" min="0" step="0.1" value={previewTime} onChange={(e) => setPreviewTime(e.target.value)} /></label>
              </div>
            </section>

            <section className="panel-card inspector">
              <div className="panel-title"><div><span className="step">03</span><strong>鏡頭檢視器</strong></div><span className="subtle">{shots.length} SHOTS</span></div>
              {selected ? <div className="inspector-content">
                <div className="inspector-id">{String(selected.id ?? "SHOT")}</div>
                <h2>{String(selected.title ?? selected.name ?? selected.id ?? "未命名鏡頭")}</h2>
                <div className="metric-row"><div><small>DURATION</small><strong>{Number(selected.duration ?? 0).toFixed(2)}s</strong></div><div><small>ACTIONS</small><strong>{selected.actions?.length ?? 0}</strong></div><div><small>REVISION</small><strong>{timeline?.revision ?? "—"}</strong></div></div>
                <div className="edit-controls">
                  <label>鏡頭時長（秒）<input type="number" min="0.05" max="3600" step="0.05" value={durationDraft} onChange={(e) => setDurationDraft(e.target.value)} /></label>
                  <button className="small-button" onClick={saveDuration} disabled={saving}>{saving ? "儲存中…" : "儲存時長"}</button>
                  <div className="order-buttons"><button className="small-button" onClick={() => moveSelectedShot(-1)} disabled={saving || shots.findIndex((shot) => String(shot.id ?? "") === selectedShot) <= 0}>↑ 前移</button><button className="small-button" onClick={() => moveSelectedShot(1)} disabled={saving || shots.findIndex((shot) => String(shot.id ?? "") === selectedShot) >= shots.length - 1}>↓ 後移</button></div>
                </div>
                <div className="inspector-note">修改會透過 CelStudio 原生 Script API 儲存，並使用 revision 樂觀鎖。若收到 409，需重新載入最新版本。</div>
              </div> : <div className="empty-inspector">載入 Episode 後選擇鏡頭。</div>}
            </section>
          </div>

          <section className="panel-card shot-panel">
            <div className="panel-title"><div><span className="step">04</span><strong>鏡頭時間軸</strong></div><span className="subtle">{timeline ? `${timeline.duration ?? 0}s TOTAL · REV ${timeline.revision ?? 0}` : "等待載入"}</span></div>
            <div className="shot-list">
              {shots.length ? shots.map((shot, index) => {
                const id = String(shot.id ?? `shot-${index + 1}`);
                return <button key={id} className={id === selectedShot ? "shot-card selected" : "shot-card"} onClick={() => { setSelectedShot(id); setPreviewTime("0"); setIsPlaying(false); setPlayheadSeconds(shots.slice(0, index).reduce((sum, item) => sum + Math.max(0, Number(item.duration ?? 0)), 0)); }}>
                  <span className="shot-index">{String(index + 1).padStart(2, "0")}</span><span className="shot-info"><strong>{String(shot.title ?? shot.name ?? id)}</strong><small>{id} · {shot.actions?.length ?? 0} actions</small></span><span className="shot-duration">{Number(shot.duration ?? 0).toFixed(1)}s</span>
                </button>;
              }) : <div className="empty-shots">Episode 載入後，鏡頭會顯示在這裡。</div>}
            </div>
          </section>

          <section className="panel-card audio-editor">
            <div className="panel-title"><div><span className="step">05</span><strong>CelStudio 原生音訊時間軸</strong></div><span className="subtle">{audioProject ? `REV ${audioProject.revision} · ${audioProject.sample_rate} HZ` : "等待載入"}</span></div>
            <div className="audio-toolbar">
              <button className="primary-button" onClick={() => { void toggleAudioPlayback().catch((err) => {
                stopScheduledAudio();
                audioClockRef.current = null;
                setIsPlaying(false);
                setError(err instanceof Error ? err.message : "音訊播放失敗");
              }); }} disabled={!timeline || !shots.length || !audioProject}>{isPlaying ? "暫停" : "播放"}</button>
              <label>播放頭（秒）<input type="number" min="0" max={timeline?.duration ?? 0} step="0.01" value={playheadSeconds.toFixed(2)} onChange={(event) => seekPlayhead(Number(event.target.value) || 0)} /></label>
              <span className="subtle">播放頭 {playbackPosition.shotId || "—"} · {playbackPosition.localTime.toFixed(2)}s</span>
              <label className="audio-file-field">匯入音訊素材<input id="audio-media-file" type="file" accept="audio/*,.wav,.mp3,.m4a,.aac,.flac,.ogg" onChange={(event) => setAudioFile(event.target.files?.[0] ?? null)} /></label>
              <button className="small-button" onClick={() => void uploadAudioMedia()} disabled={audioBusy || !audioFile}>{audioBusy ? "處理中…" : "匯入素材"}</button>
              <button className="small-button" onClick={() => void addAudioTrack()} disabled={audioBusy || !audioProject}>＋ 新增音軌</button>
              <button className="small-button" onClick={() => void restoreAudioHistory("undo")} disabled={!audioProject || audioBusy || audioHistoryBusy}>↶ 撤銷</button>
              <button className="small-button" onClick={() => void restoreAudioHistory("redo")} disabled={!audioProject || audioBusy || audioHistoryBusy}>↷ 重做</button>
              <button className="small-button danger-button" onClick={() => {
                const selected = new Set(selectedAudioClipIds);
                const operations = (audioProject?.tracks ?? []).flatMap((track) => track.clips
                  .filter((clip) => selected.has(clip.clip_id))
                  .map((clip) => ({ type: "remove_clip", track_id: track.track_id, clip_id: clip.clip_id })));
                if (operations.length) void applyAudioOperations(operations);
              }} disabled={!selectedAudioClipIds.length || audioBusy}>刪除所選片段（{selectedAudioClipIds.length}）</button>
              <label>時間軸縮放<input type="range" min="40" max="180" step="10" value={audioZoom} onChange={(event) => setAudioZoom(Number(event.target.value))} /></label>
              <label>素材位置（幀）<input type="number" min="0" value={audioStartFrame} onChange={(event) => setAudioStartFrame(event.target.value)} /></label>
              <button className="primary-button" onClick={() => void addAudioClip()} disabled={audioBusy || !audioMediaPath || !selectedAudioTrack}>加入所選音軌</button>
            </div>
            {audioMediaPath && <div className="audio-imported">已匯入：<code>{audioMediaPath}</code></div>}
            {audioProject?.tracks.length ? <div className="audio-track-list">
              <div className="audio-selection-toolbar">
                <strong>{selectedAudioClipIds.length ? `已選取 ${selectedAudioClipIds.length} 個片段` : "未選取片段"}</strong>
                <button className="small-button" disabled={audioBusy || !selectedAudioClipIds.length} onClick={() => applyAudioSelection("move-back")}>整組左移 1 秒</button>
                <button className="small-button" disabled={audioBusy || !selectedAudioClipIds.length} onClick={() => applyAudioSelection("move-forward")}>整組右移 1 秒</button>
                <button className="small-button" disabled={audioBusy || !selectedAudioClipIds.length} onClick={() => applyAudioSelection("gain-down")}>整組音量 −1 dB</button>
                <button className="small-button" disabled={audioBusy || !selectedAudioClipIds.length} onClick={() => applyAudioSelection("gain-up")}>整組音量 +1 dB</button>
                <button className="small-button" disabled={audioBusy || !selectedAudioClipIds.length} onClick={() => setSelectedAudioClipIds([])}>清除選取</button>
                <button className="small-button danger-button" disabled={audioBusy || !selectedAudioClipIds.length} onClick={() => applyAudioSelection("delete")}>刪除所選</button>
              </div>
              <div className="audio-ruler-scroll" onClick={seekFromTimelinePointer} role="presentation"><div className="audio-ruler" style={{ width: `${Math.max(2400, audioZoom * 60)}px`, backgroundImage: `repeating-linear-gradient(90deg, transparent 0, transparent ${5 * audioZoom - 1}px, #343843 ${5 * audioZoom - 1}px, #343843 ${5 * audioZoom}px)` }}>
                <div className="audio-playhead audio-playhead-ruler" style={{ left: `${playheadSeconds * audioZoom}px` }} />
                {Array.from({ length: 13 }, (_, index) => <span key={index} style={{ left: `${index * 5 * audioZoom}px` }}>{index * 5}s</span>)}
              </div></div>
              {audioProject.tracks.map((track, trackIndex) => <article className="audio-track" key={track.track_id}>
                <div className="audio-track-head">
                  <button className={selectedAudioTrack === track.track_id ? "audio-track-select active" : "audio-track-select"} onClick={() => setSelectedAudioTrack(track.track_id)}>A{String(trackIndex + 1).padStart(2, "0")} · {track.track_id.slice(0, 8)}</button>
                  <span className="subtle">{track.clips.length} CLIPS</span>
                  <button className="small-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "set_track", track_id: track.track_id, muted: !track.muted }])}>{track.muted ? "取消靜音" : "靜音"}</button>
                  <button className="small-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "set_track", track_id: track.track_id, gain_db: Math.max(-96, track.gain_db - 1) }])}>音量 −</button>
                  <span className="audio-gain">{track.gain_db.toFixed(1)} dB</span>
                  <button className="small-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "set_track", track_id: track.track_id, gain_db: Math.min(24, track.gain_db + 1) }])}>音量 ＋</button>
                  <button className="small-button danger-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "remove_track", track_id: track.track_id }])}>刪除音軌</button>
                </div>
                <div className="audio-lane-scroll" onClick={seekFromTimelinePointer} role="presentation"><div className="audio-lane" style={{ width: `${Math.max(2400, audioZoom * 60)}px`, backgroundImage: `repeating-linear-gradient(90deg, transparent 0, transparent ${5 * audioZoom - 1}px, #292d36 ${5 * audioZoom - 1}px, #292d36 ${5 * audioZoom}px)` }}>
                <div className="audio-playhead" style={{ left: `${playheadSeconds * audioZoom}px` }} />
                {track.clips.map((clip) => {
                  const waveform = audioWaveforms[clip.clip_id];
                  const sourceEnd = clip.source_out_sample ?? waveform?.total_samples ?? (clip.source_in_sample + (audioProject?.sample_rate ?? 48000));
                  const clipSeconds = Math.max(0.5, (sourceEnd - clip.source_in_sample) / (audioProject?.sample_rate ?? 48000));
                  const clipWidth = Math.max(120, clipSeconds * audioZoom);
                  const clipLeft = (clip.start_frame / projectFps) * audioZoom;
                  return <div className={`audio-clip${selectedAudioClipIds.includes(clip.clip_id) ? " selected" : ""}`} key={clip.clip_id}
                    style={{ left: `${clipLeft}px`, width: `${clipWidth}px` }}
                    onClick={(event) => {
                      event.stopPropagation();
                      if ((event.target as HTMLElement).closest("button")) return;
                      setSelectedAudioClipIds((current) => event.shiftKey
                        ? current.includes(clip.clip_id) ? current.filter((id) => id !== clip.clip_id) : [...current, clip.clip_id]
                        : current.length === 1 && current[0] === clip.clip_id ? current : [clip.clip_id]);
                    }}
                    onPointerDown={(event) => {
                      if ((event.target as HTMLElement).closest("button")) return;
                      const trimHandle = (event.target as HTMLElement).closest<HTMLElement>("[data-audio-trim]");
                      const sourceOut = clip.source_out_sample ?? waveform?.total_samples ?? null;
                      const mediaTotal = waveform?.total_samples ?? null;
                      audioDragRef.current = {
                        trackId: track.track_id, clipId: clip.clip_id, startX: event.clientX,
                        startFrame: clip.start_frame,
                        mode: trimHandle?.dataset.audioTrim === "start" ? "trim-start"
                          : trimHandle?.dataset.audioTrim === "end" ? "trim-end" : "move",
                        sourceIn: clip.source_in_sample, sourceOut, mediaTotal,
                      };
                      event.currentTarget.setPointerCapture(event.pointerId);
                    }}
                    onPointerUp={finishAudioDrag}
                    onPointerCancel={() => { audioDragRef.current = null; }}>
                    <div className="audio-trim-handle audio-trim-start" data-audio-trim="start" title="拖動裁切片段開頭" />
                    <div className="audio-clip-meta"><strong>{clip.path.split("/").pop()}</strong><span>{clip.start_frame} f · {clip.gain_db.toFixed(1)} dB · Pan {clip.pan.toFixed(2)}</span></div>
                    <div className="audio-trim-handle audio-trim-end" data-audio-trim="end" title="拖動裁切片段結尾" />
                    <div className="audio-waveform" aria-label="音訊波形">
                      {waveform?.peaks.map((peak, index) => {
                        const channel = peak.channels[0];
                        const height = Math.max(3, Math.min(100, Math.max(Math.abs(channel?.min ?? 0), Math.abs(channel?.max ?? 0)) * 100));
                        return <span key={index} style={{ height: `${height}%` }} />;
                      }) ?? <small>載入波形中…</small>}
                    </div>
                    <div className="audio-clip-actions">
                      <button className="small-button" disabled={audioBusy} onClick={() => void moveAudioClip(track.track_id, clip, -1)}>← 移動 1 秒</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => void moveAudioClip(track.track_id, clip, 1)}>移動 1 秒 →</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => trimAudioClipStart(track.track_id, clip)}>裁前 1 秒</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => trimAudioClipEnd(track.track_id, clip)}>裁後 1 秒</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "set_clip", track_id: track.track_id, clip_id: clip.clip_id, gain_db: Math.max(-96, clip.gain_db - 1) }])}>片段音量 −</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "set_clip", track_id: track.track_id, clip_id: clip.clip_id, gain_db: Math.min(24, clip.gain_db + 1) }])}>片段音量 ＋</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "set_clip", track_id: track.track_id, clip_id: clip.clip_id, pan: Math.max(-1, clip.pan - 0.1) }])}>聲像 ←</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "set_clip", track_id: track.track_id, clip_id: clip.clip_id, pan: Math.min(1, clip.pan + 0.1) }])}>聲像 →</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "set_clip", track_id: track.track_id, clip_id: clip.clip_id, fade_in_frames: timeline?.fps ?? 24, fade_out_frames: timeline?.fps ?? 24 }])}>淡入淡出 1 秒</button>
                      <button className="small-button" disabled={audioBusy} onClick={() => void splitAudioClip(track.track_id, clip)}>分割</button>
                      <button className="small-button danger-button" disabled={audioBusy} onClick={() => void applyAudioOperations([{ type: "remove_clip", track_id: track.track_id, clip_id: clip.clip_id }])}>刪除片段</button>
                    </div>
                  </div>;
                })}
                {!track.clips.length && <div className="audio-empty">選取此音軌後，匯入素材並加入片段。</div>}
                </div></div>
              </article>)}
            </div> : <div className="audio-empty">尚無音軌。先新增音軌，再匯入音訊並加入時間軸。所有編輯均儲存到 CelStudio 原生 Episode AudioProject。</div>}
          </section>

          <section className="panel-card action-editor">
            <div className="panel-title"><div><span className="step">06</span><strong>原生動作編輯器</strong></div><span className="subtle">{selected?.actions?.length ?? 0} ACTIONS · {timeline ? `REV ${timeline.revision ?? 0}` : "未載入"}</span></div>
            {selected ? <>
              <div className="action-list">
                {(selected.actions ?? []).map((action, index) => <div className="action-row" key={index}>
                  <div><strong>{String(action.do ?? "unknown")}</strong><small>on: {String(action.on ?? "—")} · {Object.keys(action).filter((key) => key !== "on" && key !== "do").length} params</small></div>
                  <div className="action-buttons"><button className="small-button" onClick={() => editAction(index, action)}>編輯</button><button className="small-button danger-button" onClick={() => removeAction(index)} disabled={saving}>刪除</button></div>
                </div>)}
                {!selected.actions?.length && <div className="empty-shots">這個鏡頭目前沒有動作。</div>}
              </div>
              <div className="action-form">
                <div className="form-heading">{editingActionIndex === null ? "新增動作" : `編輯動作 #${editingActionIndex + 1}`}</div>
                {rawActionMode ? <>
                  <label className="raw-action-editor">原生 CelStudio 動作 JSON<textarea rows={10} spellCheck={false} value={rawActionDraft} onChange={(e) => setRawActionDraft(e.target.value)} /></label>
                  <div className="action-form-footer"><span>此動作不在目前 catalogue 中；保留原生欄位，直接以 JSON 編輯。</span><div><button className="small-button" onClick={() => { setEditingActionIndex(null); setRawActionMode(false); setRawActionDraft(""); }} disabled={saving}>取消</button><button className="primary-button" onClick={saveAction} disabled={saving}>{saving ? "儲存中…" : "更新原生動作"}</button></div></div>
                </> : <>
                                  <div className="action-form-grid">
                  <label>類型<select value={verbGroup} onChange={(e) => { setVerbGroup(e.target.value); setActionTarget(e.target.value === "shot" ? "shot" : ""); }}><option value="actor">Actor</option><option value="prop">Prop</option><option value="shot">Shot / Camera</option></select></label>
                  <label>CelStudio 動作<select value={verbName} onChange={(e) => selectVerb(e.target.value)}>{verbOptions.map((verb) => <option key={verb.name} value={verb.name}>{verb.name}</option>)}</select></label>
                  <label>目標<select value={targetOptions.includes(actionTarget) ? actionTarget : "__custom"} onChange={(e) => setActionTarget(e.target.value === "__custom" ? "" : e.target.value)}>{targetOptions.map((target) => <option key={target} value={target}>{target}</option>)}<option value="__custom">自訂 ID…</option></select></label>
                  {(!targetOptions.length || !targetOptions.includes(actionTarget)) && verbGroup !== "shot" && <label>目標 ID<input value={actionTarget} onChange={(e) => setActionTarget(e.target.value)} placeholder="CelStudio actor / prop ID" /></label>}
                </div>
                <div className="parameter-grid">
                  {(selectedVerb?.params ?? []).map((param) => <label key={param.name}>{param.name}{param.required ? " *" : ""}<input value={parameterDrafts[param.name] ?? ""} onChange={(e) => setParameterDrafts((current) => ({ ...current, [param.name]: e.target.value }))} placeholder={param.default === undefined ? "輸入 JSON 值或文字" : `預設：${JSON.stringify(param.default)}`} /></label>)}
                </div>
                <div className="action-form-footer"><span>參數依 CelStudio pinned catalogue 動態產生；數字、布林、陣列請使用 JSON 格式。</span><div><button className="small-button" onClick={() => { setEditingActionIndex(null); setParameterDrafts({}); setRawActionMode(false); setRawActionDraft(""); }} disabled={saving}>取消</button><button className="primary-button" onClick={saveAction} disabled={saving || !selectedVerb}>{saving ? "儲存中…" : editingActionIndex === null ? "新增動作" : "更新動作"}</button></div></div>
                </>}
              </div>
            </> : <div className="empty-shots">請先載入並選擇一個鏡頭。</div>}
          </section>

          <section className="panel-card catalogue-panel">
            <div className="panel-title"><div><span className="step">07</span><strong>CelStudio 原生動作目錄</strong></div><span className="subtle">{catalogue ? "LOADED FROM RUNTIME" : "等待載入"}</span></div>
            {catalogue ? <div className="catalogue-grid">
              {catalogueVerbGroups.map(([group, entries]) => <div className="catalogue-group" key={group}><small>{group.toUpperCase()}</small><strong>{entries && typeof entries === "object" ? Object.keys(entries as object).length : 0} verbs</strong></div>)}
              <div className="catalogue-group"><small>CHANNELS</small><strong>{Object.keys(catalogue.channels ?? {}).length}</strong></div>
              <div className="catalogue-group"><small>EXPRESSIONS</small><strong>{catalogue.expressions?.length ?? 0}</strong></div>
              <div className="catalogue-group"><small>EASING</small><strong>{catalogue.eases?.length ?? 0}</strong></div>
            </div> : <div className="empty-shots">動作選單會直接讀取 CelStudio catalogue，不在 CineStage 重複硬編碼。</div>}
          </section>
          <footer> CINESTAGE · DIRECTOR-FIRST PRODUCTION · POWERED BY CELSTUDIO </footer>
        </section>
      </section>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
