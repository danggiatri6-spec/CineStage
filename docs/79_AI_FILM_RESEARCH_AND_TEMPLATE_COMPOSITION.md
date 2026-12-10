# AI Film Project Research Registry and Shot Template Composer

## Film project research registry

`cinestage.execution.film_project_research` imports a caller-supplied JSON manifest.
It preserves original creator files and keeps creator statements, published results,
visual observations and analyst inferences as distinct evidence origins.

A project record pins an optional repository revision and describes access status.
A public repository is not automatically a downloadable film project; unavailable
projects cannot claim extracted assets. Each shot links to explicit prompt,
storyboard, reference, output, creator-intent and analysis asset IDs. Links to
unknown assets are rejected.

This module does not crawl GitHub, fetch binary media, execute ComfyUI graphs, or
claim that a source is licensed for redistribution. A later repository crawler
must pin the revision and provide verified file metadata to this importer.

## Shot template composer

`cinestage.execution.shot_template_composer` composes deterministic candidate
templates across shot/action/style/continuity categories. It filters by task,
tags and required reference roles, then ranks candidates deterministically.

The composer returns suggestions rather than mutating StructuredShotIntent.
Creator-locked fields are never suggested. Conflicting values are surfaced as
director-review conflicts instead of being silently overwritten.

## Scene package compatibility fix

`cinestage.scenes.scene_continuity` re-exports the canonical contracts from
`cinestage.execution.scene_continuity`. This avoids duplicate Pydantic schemas
while satisfying the scene repository and API import namespace.
