# API contract

`contracts/openapi.yaml` is authoritative. It defines each phase's access rules, fields,
empty states, status enums, pagination and errors before anything consumes them.

## Changing it

1. Edit `contracts/openapi.yaml`.
2. `npm --prefix frontend run types` to regenerate `frontend/src/api/schema.d.ts`.
3. Implement the provider, then the consumer.
4. Update `contracts/fixtures/` (named `<Schema>.<case>.json`) and the docs.
5. `make test`.

Tests fail if routes or request fields differ from the contract, if a response or fixture
does not validate, or if the generated types are stale.

## Compatibility

- **Additive changes** are allowed in place: new endpoints, new optional request fields, new
  response fields. Clients must ignore unknown response fields. (Response schemas set
  `additionalProperties: false` so the server cannot drift without a contract edit.)
- **Breaking changes**: removing or renaming a field, adding a required request field,
  changing a type or meaning, or adding a value to an enum that clients switch on.
- A breaking change to a public API (Phase 3 onward, `/api/public/…`) gets a new versioned
  path such as `/api/public/v2/…`; the old path stays until its consumers have moved.
  Dashboard APIs ship with the dashboard and change together.
