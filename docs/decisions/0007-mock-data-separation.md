# ADR 0007: Mock data only through the data access layer

**Status:** Accepted (2026-11-28)

**Context.** UI work needs realistic data before integrations exist, but mock data must never be mistaken for real results.

**Decision.** Mock data lives only in `apps/web/src/lib/mock/`. Data access functions return `{ source: "supabase" | "mock", data }`: real queries when Supabase is configured, mock data only in demo mode. Pages render the sample-data banner whenever `source === "mock"`. Mock and real data are never mixed in one response.

**Consequences.** Configuring Supabase switches every screen to real (possibly empty) data at once. Each mock export is deleted when its real source lands.
