# Commit compact Experiment evidence manifests

Result consolidation commits an immutable Evidence manifest beside each completed Experiment record. The manifest preserves metrics, provenance, artifact digests, and source links after external artifacts expire, while raw traces and model checkpoints remain outside Git to avoid turning the repository into an artifact store.
