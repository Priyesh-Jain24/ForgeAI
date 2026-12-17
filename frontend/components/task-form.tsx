import { useState } from "react";
import { Plus, LoaderCircle } from "lucide-react";
import { Button } from "./ui/button";
import {
  kindTitles,
  models,
  names,
  type Workspace,
  type Task,
  type Model,
  type Kind,
  type Strategy,
} from "@/lib/api";
const kindInfo: Record<Kind, string> = {
  find: "Search filtered Python files for literal text.",
  inspect: "Inspect Python code with local Ollama.",
  demo: "Run the scripted shipping repair with Docker. Each edit requires review.",
  "fix-shipping":
    "Ask Ollama to fix the shipping fixture in Docker. Each edit requires review.",
};
export function TaskForm({
  data,
  busy,
  error,
  setup,
  submit,
}: {
  data: Workspace;
  busy: boolean;
  error: string;
  setup: () => void;
  submit: (t: Task) => void;
}) {
  const sample = data.session.preview;
  const [strategy, setStrategy] = useState<Strategy>("single");
  const [kind, setKind] = useState<Kind>("find"),
    [repo, setRepo] = useState(
      data.repos.includes("shipping") ? "shipping" : data.repos[0],
    ),
    [prompt, setPrompt] = useState(""),
    [override, setOverride] = useState<Model | null>(null);
  return (
    <form
      className="form"
      onSubmit={(e) => {
        e.preventDefault();
        const live = kind === "inspect" || kind === "fix-shipping";
        submit({
          kind,
          strategy: kind === "fix-shipping" ? strategy : undefined,
          repository:
            kind === "demo" || kind === "fix-shipping" ? "shipping" : repo,
          prompt: kind === "demo" ? undefined : prompt.trim(),
          model: live ? (override ?? data.model) : undefined,
        });
      }}
    >
      <label>
        Task type
        <select value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
          {(Object.keys(kindTitles) as Kind[]).map((k) => (
            <option key={k} value={k}>
              {kindTitles[k]}
            </option>
          ))}
        </select>
      </label>
      <small>{kindInfo[kind]}</small>
      <label>
        Repository
        <select
          value={kind === "demo" || kind === "fix-shipping" ? "shipping" : repo}
          disabled={kind === "demo" || kind === "fix-shipping"}
          onChange={(e) => setRepo(e.target.value)}
        >
          {data.repos.map((r) => (
            <option key={r}>{r}</option>
          ))}
        </select>
      </label>
      {kind !== "demo" && (
        <label>
          {kind === "find" ? "Literal text" : "Instructions"}
          <textarea
            required
            maxLength={kind === "find" ? 120 : 1200}
            value={prompt}
            placeholder="Describe the task without credentials…"
            onChange={(e) => setPrompt(e.target.value.replace(/[\r\n]/g, " "))}
          />
        </label>
      )}
      {(kind === "inspect" || kind === "fix-shipping") && (
        <label>
          Local model
          <select
            value={override ?? data.model}
            onChange={(e) => setOverride(e.target.value as Model)}
          >
            {models.map((m) => (
              <option value={m} key={m}>
                {names[m]}
              </option>
            ))}
          </select>
        </label>
      )}
      {kind === "fix-shipping" && (
        <StrategyPicker value={strategy} onChange={setStrategy} />
      )}
      <Button
        type={sample ? "button" : "submit"}
        onClick={() => {
          if (sample) setup();
        }}
        disabled={
          busy || !!error || (!sample && kind !== "demo" && !prompt.trim())
        }
      >
        {busy ? <LoaderCircle className="animate-spin" /> : <Plus size={16} />}
        {sample ? "Connect API to submit" : "Submit task"}
      </Button>
    </form>
  );
}

export function StrategyPicker({
  value,
  onChange,
}: {
  value: Strategy;
  onChange: (value: Strategy) => void;
}) {
  return (
    <label className="flex flex-wrap gap-2 items-center">
      Coding strategy
      <select
        className="rounded-md bg-zinc-900 p-2"
        value={value}
        onChange={(e) => onChange(e.target.value as Strategy)}
      >
        <option value="single">Single agent</option>
        <option value="team">Five agents � sequential</option>
      </select>
    </label>
  );
}
