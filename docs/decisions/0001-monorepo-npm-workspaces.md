# ADR 0001: Monorepo with npm workspaces

**Status:** Accepted (2026-11-28)

**Context.** The web app, shared contracts and the Python worker change together, and contracts must not drift.

**Decision.** One repository: `apps/web`, `apps/worker`, `packages/shared-types`, `packages/api-contracts`, `supabase`, `docs`. Use npm workspaces (already installed, no extra tool). Packages ship TypeScript source compiled by Next (`transpilePackages`), so there is no build step.

**Consequences.** Atomic cross-cutting changes are possible. The Python worker sits outside npm workspaces and has its own `pyproject.toml`. Turborepo/pnpm can be added later if build times demand it.
