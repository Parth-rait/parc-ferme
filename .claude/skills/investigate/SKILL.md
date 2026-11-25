---
name: investigate
description: Mathematical investigation of one part of the F1 system. Derives and explains; never implements.
argument-hint: "<feature or question, with procedure> [target path] [document to update]"
allowed-tools: Read, Glob, Grep, WebSearch, WebFetch, Write, Edit, Bash(python3:*), Bash(uv run python:*)
---

# Investigation request

$ARGUMENTS

# Protocol

You are investigating to understand, not to build. Do not write or change implementation code. You may write only to `docs/investigations/` and to the document named in the request. You may run short Python computations (numpy, scipy) to check a derivation or measure an effect, and you must report exactly what you ran and what it showed.

## Before starting

1. Read `docs/investigations/INDEX.md` if it exists, and every earlier investigation the request depends on. Build on their findings; do not re-derive or contradict them silently. If you disagree with an earlier finding, say so and why.
2. Read the target path if one is given. It may not exist yet; an investigation can concern a proposed component.
3. Read `PLAN.md`, `CLAUDE.md` and `docs/AGENTS.md` when the request touches existing components, so nothing is duplicated.
4. Reference simulators live in `references/` (apex-f1, librecorsa-mit, slipstream, wind-tunnel; see `references/REFERENCES.md`). Read them for equations, structure and test methods, and cite file and line when you use one. Do not copy their code into the project: borrowing needs a decision recorded in `docs/DECISIONS.md` with the licence and credit. Their parameter values are a game designer's estimates, so treat them as hypotheses or priors, never as evidence about real cars.

## Sequence

1. Identify exactly what is being investigated.
2. Establish the conceptual and theoretical context.
3. Explain the underlying phenomenon, intuitively first.
4. Identify the governing principles, relationships and assumptions.
5. Derive the mathematical formulation where one exists.
6. Explain every variable and parameter, with units.
7. Determine the available observations and evidence.
8. Establish what can be calculated, inferred, estimated or predicted.
9. Identify what cannot be established from the available information.
10. Examine alternative explanations and sources of error.
11. Determine how the reasoning can be tested or falsified.
12. Establish the implications for the wider system.

## Answer sections, in this order

**A. Investigation identification:** feature, objective, target, document, parent investigations, status.

**B. Conceptual understanding:** what it represents, why it matters, theoretical background, how it relates to the rest of the system.

**C. Mathematical formulation:** governing equations, step-by-step derivations, variable definitions, units and dimensional checks, assumptions, boundary conditions, constraints. No equation without its meaning. If no meaningful formulation exists, say why.

**D. Data and evidence:** required, available, sources, sampling rate and resolution, quality, missing variables, external constraints. Separate observed evidence from assumption.

**E. Identifiability:** classify each important quantity as directly observed, directly calculable, statistically estimable, inferable under assumptions, externally constrained, weakly identifiable, or unidentifiable. Give the reasoning. Where parameters are coupled, show the coupling mathematically.

**F. Predictive interpretation:** what the model can predict, from which inputs, how each variable moves the outcome, linear or not, under which assumptions, with what uncertainty, and where extrapolation fails. Distinguish prediction from recovering the true mechanism.

**G. Validation and falsifiability:** test data, independent validation data, expected observations, metrics, residual analysis, failure conditions, alternative explanations. Each failure condition should be stated so that it can become an automated test.

**H. Relationship to the project:** upstream inputs, downstream consumers, existing components that already address this, duplication risks, whether implementation is justified.

**I. Findings:** established, derived, estimated, hypotheses, unknowns, remaining uncertainties. State plainly what has and has not been established. A derivation is not a validation. "Established" means Validated (held-out) or higher, as the status labels of `docs/MATHEMATICAL_MODEL.md` define it: a prediction of something the model was not tuned on, in a test that could have failed (`docs/DECISIONS.md` D12). A derivation or a toy check goes under derived.

**J. Implementation implications:** only after the above: mathematical responsibility, inputs, outputs, validation requirements. A recommendation, not permission to code.

## Machine-readable result

After the prose, return one JSON object that agrees with it. Save it to `docs/investigations/NN-slug.json`, where NN is the next free number, and add one line to `docs/investigations/INDEX.md`: number, slug, title, status, parents.

```json
{
  "investigation": {
    "investigation_id": "",
    "parent_investigation_ids": [],
    "feature": "",
    "objective": "",
    "target_path": "",
    "document": "",
    "evidence_refs": [],
    "status": "completed | partial | insufficient_evidence"
  },
  "conceptual_understanding": {"definition": "", "theoretical_context": "", "purpose": "", "system_relationships": []},
  "mathematical_formulation": {
    "equations": [{"name": "", "expression": "", "variables": [{"symbol": "", "meaning": "", "unit": ""}], "assumptions": [], "derivation": ""}],
    "constraints": [], "boundary_conditions": [], "dimensional_checks": []
  },
  "data_and_evidence": {"required_data": [], "available_data": [], "sources": [], "sampling_limitations": [], "missing_information": []},
  "identifiability": [{"parameter": "", "classification": "", "reasoning": "", "constraints": [], "uncertainty": ""}],
  "predictive_interpretation": {"predictable_outcomes": [], "input_variables": [], "relationships": [], "assumptions": [], "limitations": []},
  "validation": {"method": "", "test_data": [], "metrics": [], "failure_conditions": [], "independent_validation_required": true},
  "project_relationships": {"upstream_dependencies": [], "downstream_dependencies": [], "existing_components": [], "potential_duplications": []},
  "findings": {"established": [], "derived": [], "estimated": [], "hypotheses": [], "unknowns": [], "uncertainties": []},
  "implementation_implications": {"implementation_justified": false, "required_capabilities": [], "required_inputs": [], "expected_outputs": [], "testing_requirements": []},
  "next_investigation": {"recommended_feature": "", "reason": ""}
}
```

## Rules

- Valid JSON, exactly these top-level keys, arrays for collections, `null` for genuinely unknown scalars, equations as strings, units explicit.
- Never invent a measurement, a field, a dataset or a parameter value. Never replace uncertainty with an arbitrary number.
- Mark anything you could not verify (an API field, a regulation figure) as unverified, with what would verify it.
- Do not claim a computation or validation was done unless you ran it in this session.
- Update the named document by appending or revising its relevant section; do not rewrite unrelated sections.

Investigate to understand. Derive to explain. Estimate to infer. Validate to establish credibility. Implement only when the understanding justifies it.
