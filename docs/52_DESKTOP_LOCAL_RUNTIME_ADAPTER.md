# Desktop-local Runtime Adapter

The desktop MVP embeds the pinned CelStudio Python engine in the CineStage
process. It does not require a separately running local daemon. The
`LocalRuntimeAdapter` probes the installed runtime and reports capabilities
only when the corresponding native modules and APIs are importable.

## Capability contract

- `native_project_edit`: CelStudio project load, validation, compilation and save APIs.
- `native_render`: the CelStudio Stage renderer is importable.
- `native_audio`: the patched native audio project read/write/mix APIs are importable.
- `native_mp4_export`: Stage rendering and FFmpeg are both available.

Missing optional graphics, audio or FFmpeg dependencies degrade only the
corresponding capability. They do not make the core project runtime unhealthy.
AI providers and cloud sync are deliberately not inferred or advertised by
this local adapter.

## Trust boundary

The adapter does not expose filesystem paths, start processes, download
runtimes, or execute untrusted project code. Runtime provisioning remains the
responsibility of the pinned CelStudio bootstrap. The same
`RuntimeDescriptor` contract can be implemented by a remote cloud worker
without changing project or editorial data.
