# Alpha Release Checklist

Candidate package version `0.1.0a1`. Proposed Git tag `v0.1.0-alpha.1`. Review status is **CONDITIONAL for a private candidate, BLOCKED for publication**.

- [x] Check prior versions, tags and releases. No existing tag or release conflicts with this identifier.
- [x] Review and integrate the base conformance core through PR #29. Preserve the CE-01/02/03 artifacts and the CE-02 accounting formulas.
- [x] Pass the local locked checks, generated accounting properties and engine regression tests. See [the validation record](M1_VALIDATION.md).
- [x] Build wheel and sdist, inspect package contents and verify wheel installation outside the checkout on Python 3.12 and 3.13.
- [x] Reproduce the standalone control and deliberate failure, including exit codes, first failing checkpoint and report hashes.
- [x] Document the capture contract, adapter limits, distribution inventory and external evaluation task. [Engine compatibility](../architecture/ENGINE_COMPATIBILITY.md) · [Evaluation brief](../research/M1_EVALUATION.md)
- [ ] Review and integrate the M1 milestone PR.
- [ ] Resolve #4 with an approved project license, notice review and matching package metadata. Review any sample to be shared. [Compliance](RELEASE_COMPLIANCE.md)
- [ ] Complete hosted CI on the release candidate or obtain an explicit owner exception. Billing is tracked in #22.
- [ ] Obtain authorization for the release destination, Git tag and publication.

After approval, rebuild from the reviewed commit, record the wheel and sdist SHA-256, verify a clean install against those exact artifacts, and attach the approved sample and release notes. Recheck the archive inventory after adding license metadata. External feedback remains tracked separately from build and release verification.
