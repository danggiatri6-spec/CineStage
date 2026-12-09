# Native Performance Integration CI

The native performance gate provisions the pinned CelStudio source at the locked
commit, applies the CineStage patch overlay, and runs the deterministic
phoneme-to-viseme unit suite plus real upstream Puppet compilation tests.

The gate verifies that:
- explicit aligner-provided viseme labels map to the three native mouth channels;
- silence gaps produce neutral mouth boundaries;
- contiguous speech does not gain redundant neutral keys;
- speech resuming after a silence gap closes at the segment boundary;
- final open-mouth poses close at the exclusive shot boundary; and
- the generated actions pass CelStudio validation and compile into Puppet mouth
  channels using the actual pinned engine.

This gate does not claim speech synthesis or automatic phoneme alignment.
