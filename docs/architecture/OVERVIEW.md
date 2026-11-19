# Architecture Overview

RIFT-Bench uses one Python package. Start with the scenario protocol and an offline replay pipeline. Add modules as their contracts are implemented.

1. **Canonical contracts** define market events, policy observations, order intents, fills, and scenarios. The contracts will specify timestamps, units, ordering, and identifiers.
2. **Data and scenario inputs** supply a reference market trace, nominal assumptions, intervention parameters, and seeds. Start with authored synthetic data.
3. **Interventions** define which part of the experiment changes. An observation intervention derives the input visible to the policy without altering the reference trace. An execution intervention changes the engine assumptions. A regime intervention may change the reference trace itself.
4. **Policies and engines** convert available observations into simulated order intents and fills through explicit interfaces. The reference simulator supplies controlled behavior. An adapter for one external engine is part of the MVP.
5. **Evaluation and reporting** align nominal and intervened runs, compute decision and ranking changes, and report risk constraints and uncertainty. The report references the code, data identity, engine, configuration, and seeds.

Use deterministic tie-breaking and explicit input availability times. Each paired run starts from a fresh policy and engine state. Document any semantic differences between engines before interpreting their divergence. The CLI and Python SDK will run suites against the same contracts. The explorer will consume the versioned reports.
