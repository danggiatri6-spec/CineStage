# 17 · Open-source Audit Register

## Policy
A project being public on GitHub does not mean its code, weights, datasets or outputs are unrestricted. Audit these separately before copying, packaging or distributing.

## Candidate projects (not yet approved)
| Project | Potential use | Audit status |
|---|---|---|
| [CartoonAI / Cel Studio](https://github.com/scorpile/CartoonAI) | 2D staging, character/scene authoring concepts | Pending source, license and dependency audit |
| [OpenBone](https://github.com/UXCentury/open-bone) | 2D skeletal animation concepts | Pending |
| [Synfig](https://github.com/synfig/synfig) | 2D animation/editor components or workflow study | Pending |
| [Fanimate](https://github.com/toonittmedia/fanimate) | animation/video workflow research | Pending |
| [Wan-Animate-2](https://github.com/Wan-Video/Wan-Animate-2) | character animation/performance generation | Pending code, weights and terms audit |
| [Wan2.2](https://github.com/Wan-Video/Wan2.2) | video generation backend | Pending code, weights and commercial-use audit |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | local workflow execution | Pending license, extension and deployment audit |
| [DWPose](https://github.com/IDEA-Research/DWPose) | pose estimation | Pending |
| [SAM2](https://github.com/facebookresearch/sam2) | segmentation | Pending |
| [CoTracker](https://github.com/facebookresearch/co-tracker) | point tracking | Pending |
| [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) | editorial interchange | Pending |
| [FFmpeg](https://github.com/FFmpeg/FFmpeg) | media processing | Pending build configuration and LGPL/GPL implications |
| [MoviePy](https://github.com/Zulko/moviepy) | Python media editing utilities | Pending |

## Required audit record
Repository URL and commit SHA; code license; model/weight license; dataset terms; dependencies and transitive licenses; last activity/release; supported platforms; API stability; installation footprint; security posture; integration test; attribution obligations; commercial redistribution limits; decision and reviewer.

## Decision labels
- **Approved:** use permitted for the intended distribution and tested.
- **Conditional:** permitted only with stated restrictions or optional installation.
- **Research only:** useful reference, no code/weights copied.
- **Rejected:** incompatible license, security, maintenance or technical fit.

## AVFS migration
AVFS is a separate historical project. Audit its current HEAD and working tree before extracting reusable components. Candidate reusable areas include job persistence, provider routing, asset versioning and tests. Do not copy code until provenance, license and architectural fit are confirmed. Never modify AVFS as a side effect of CineStage work.
