# Native CelStudio API integration

The local CineStage API now mounts `/api/v1/celstudio/projects` alongside Director Core and Execution routes.

## Routes

- `GET /{project_id}`: native effective script via CelStudio `load()`.
- `GET /{project_id}/raw`: stored script via `load_raw()`.
- `POST /{project_id}/validate`: native `check()` diagnostics.
- `POST /{project_id}/compile`: native `compile_project()`, returning the native film object and generated path.
- `PUT /{project_id}`: native `save()`, including optional optimistic `expected_revision`.

All routes are under `/api/v1/celstudio/projects`.

## Trusted project registration

Deployment/bootstrap code must call `configure_celstudio_projects(app, mapping, adapter=None)` from `cinestage.director.api`. The mapping is a trusted dictionary of path-safe project IDs to local project directories containing `script.json`. Request bodies and URL parameters cannot supply filesystem paths. An adapter can be injected for testing; otherwise the pinned CelStudio runtime is imported at configuration time.

Until a deployment registers projects and installs CelStudio, the routes return HTTP 503. Unknown project IDs return 404. Native script validation errors are returned as client errors; revision conflicts are returned as HTTP 409.

## Security and scope

This is a local operator API, not a multi-tenant public project service. It intentionally does not expose arbitrary path access. Before remote/multi-user deployment, add authenticated project-level authorization and isolate project roots per principal. The API does not itself invoke image/video providers or incur generation charges.

## Tests

The HTTP tests use an injected fake adapter to verify route wiring, response shape, revision forwarding and missing-runtime behavior. They do not replace an integration test against a real CelStudio installation.
