# NBT Evo distribution

- Public main contains only minimal SSH and release deployment tools, their tests, reviewed application releases under releases/ and short user instructions. Use Russian prose and English filenames.
- Development, app sources, environment automation, research tools and build instructions belong in the separate private sibling nbt_evo_build. Never merge its history here. Keep research/, private/, local settings, keys, vehicle identifiers, HU dumps, SDKs and raw logs out of both Git repositories.
- Inspect staged changes and run offline tests before publication. Commit and push scoped work to main in both repositories automatically without asking for confirmation. Never include unrelated changes.
- Only publish reviewed app ELF files with versioned checksums and distribution rights. Distinguish built, tested locally and verified on a real HU.
- The owner runs dependency fetch and environment deployment unless explicitly requested. Vehicle network diagnostics on the owned car are authorized. Do not infer permission for persistent changes, reset, flashing or disclosure. Keep changes reversible, verify readback and rollback. External relays require existing authorization for the data and recipient. Feature Installer is excluded.
