import { api, type Workspace, type Details, pending } from "./api";
import { preview } from "./preview";
export async function load(
  previous: Workspace | null,
  selected: string,
): Promise<Workspace> {
  const session = await api.session();
  if (session.preview)
    return previous?.session.preview
      ? previous
      : preview(Math.floor(Date.now() / 1000));
  const [runs, repos, { model }] = await Promise.all([
    api.runs(),
    api.repos(),
    api.settings(),
  ]);
  if (
    selected &&
    !runs.some((r) => r.id === selected) &&
    previous &&
    !previous.session.preview
  ) {
    const old = await api.status(selected);
    runs.push(old);
  }
  const details: Record<string, Details> = {};
  const missing = runs.filter((r) => {
    if (
      previous &&
      !previous.session.preview &&
      previous.session.reviewer === session.reviewer &&
      previous.details[r.id] &&
      (!session.reviewer ||
        !pending(r.status) ||
        previous.details[r.id].proposal) &&
      previous.runs.find((a) => a.id === r.id)?.seq === r.seq
    ) {
      details[r.id] = previous.details[r.id];
      return false;
    }
    return true;
  });
  for (let i = 0; i < missing.length; i += 5) {
    await Promise.all(
      missing.slice(i, i + 5).map(async (r) => {
        const events = await api.history(r.id);
        const proposal =
          session.reviewer && pending(r.status)
            ? await api.proposal(r.id).catch(() => undefined)
            : undefined;
        details[r.id] = { events, proposal };
      }),
    );
  }
  return { session, runs, repos, model, details };
}
