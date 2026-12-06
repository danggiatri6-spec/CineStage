# CelStudio upstream pin and native adapter

Target: scorpile/CartoonAI
Audited upstream commit: ebda4deae5753768e5b42136981799b6fcdbf466
License: MIT. Preserve the upstream copyright and license notice when redistributing copied or adapted portions.

## Verified native project API

The upstream celstudio/v2/project.py provides normalize, load, load_raw, check, compile_script, compile_project and save. load() resolves series inheritance for episodes; load_raw() returns the stored episode script. check() returns diagnostics with path and message. compile_project() validates, compiles and writes film.json. save() compiles before writing, checks expect_revision, preserves a previous script and writes native film output.

The compiler depends on the upstream direct, puppet, anim and i18n modules. requirements.txt currently specifies Pillow, NumPy and skia-python. CineStage does not vendor these modules or duplicate their compiler.

## CineStage integration

backend/src/cinestage/celstudio/native.py delegates load, raw load, validation, compilation and save to the installed celstudio.v2.project module. A module can be injected for tests; from_installed_runtime() imports the separately installed upstream runtime.

The CineStage core remains installable without Skia. Deployments enabling the native CelStudio stage/compiler must install the pinned upstream source and its dependencies explicitly.

## Compatibility contract

1. Native script.json remains the source of truth.
2. Native film.json is generated only by CelStudio's compiler.
3. Series inheritance and revision handling remain owned by CelStudio.
4. Director Intent, Asset Bible metadata and generation provenance remain CineStage extensions/adapters; they must not silently rewrite native script fields.
5. Upgrade the upstream pin only after fixture and integration tests pass.

## Verification boundary

Adapter unit tests use a fake module to verify delegation and error handling. They do not claim that the upstream renderer/compiler has been installed or exercised in CI. A later integration job must install the pinned checkout and run real fixture projects, including a series episode with inherited assets.
