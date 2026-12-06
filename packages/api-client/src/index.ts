// Stable entry point for the generated contract. `schema.d.ts` is produced by
// `make client` from docs/openapi.json and must never be edited by hand.
import type { components, operations, paths } from './schema';

export type { components, operations, paths };
export type Schemas = components['schemas'];
