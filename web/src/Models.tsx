import { ChevronDown } from "lucide-react";
import { modelName } from "./format";
import { PHASES, STAGES, stageOf } from "./stages";
import type { Model, Options } from "./types";

/** The models for a run: one for planning, one for code, and others for single roles. */
export interface Choice {
  provider: string;
  model: string;
  codeModel: string;
  roles: Record<string, string>;
}

/** The defaults of a provider, or of the first one. */
export function defaults(options: Options, id?: string): Choice | undefined {
  const provider = options.providers.find((p) => p.id === id) ?? options.providers[0];
  return (
    provider && {
      provider: provider.id,
      model: provider.model,
      codeModel: provider.code_model,
      roles: {},
    }
  );
}

interface Props {
  options: Options;
  choice: Choice;
  onChange: (choice: Choice) => void;
}

/** The provider, if there are several, and the two models that most people need. */
export function MainModels({ options, choice, onChange }: Props) {
  const models = options.models.filter((m) => m.provider === choice.provider);
  const label = options.providers.find((p) => p.id === choice.provider)?.label ?? "";
  return (
    <>
      {options.providers.length > 1 ? (
        <label className="model">
          <select
            aria-label="Provider"
            value={choice.provider}
            onChange={(e) => onChange(defaults(options, e.target.value) ?? choice)}
          >
            {options.providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
          <b>{label}</b>
          <ChevronDown />
        </label>
      ) : (
        <span className="provider">{label}</span>
      )}
      <MainMenu
        label="Plans"
        models={models}
        value={choice.model}
        onChange={(model) => onChange({ ...choice, model })}
      />
      <MainMenu
        label="Codes"
        models={models}
        value={choice.codeModel}
        onChange={(codeModel) => onChange({ ...choice, codeModel })}
      />
    </>
  );
}

function MainMenu({
  label,
  models,
  value,
  onChange,
}: {
  label: string;
  models: Model[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="model">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {models.some((m) => m.id === value) || <option value={value}>{modelName(value)}</option>}
        <ModelOptions models={models} />
      </select>
      <b>{modelName(value)}</b>
      <ChevronDown />
    </label>
  );
}

const ModelOptions = ({ models }: { models: Model[] }) =>
  models.map((m) => (
    <option key={m.id} value={m.id}>
      {m.name} (${price(m.price_in)} in, ${price(m.price_out)} out per million tokens)
    </option>
  ));

const price = (usd: number) => Number(usd.toFixed(3));

/** Every role under its tier, each with a model of its own if the person wants. */
export function RoleModels({ options, choice, onChange }: Props) {
  const measured =
    Object.keys(choice.roles).length === 0 &&
    options.measured.some(([plan, code]) => plan === choice.model && code === choice.codeModel);
  const set = (ids: string[], model: string) => {
    const roles = { ...choice.roles };
    for (const id of ids) {
      if (model) roles[id] = model;
      else delete roles[id];
    }
    onChange({ ...choice, roles });
  };
  const all = (
    <>
      {options.providers.map((p) => (
        <optgroup key={p.id} label={p.label}>
          <ModelOptions models={options.models.filter((m) => m.provider === p.id)} />
        </optgroup>
      ))}
    </>
  );
  return (
    <div className="role-models">
      <p className="hint">
        Each role uses the Plans or the Codes model until you give it its own.{" "}
        <b>
          {measured
            ? "This mix has published test results."
            : "This mix is not tested yet, so its results may differ."}
        </b>
        {Object.keys(choice.roles).length > 0 && (
          <button onClick={() => onChange({ ...choice, roles: {} })}>Reset all roles</button>
        )}
      </p>
      {tiers(options).map(({ name, roles }) => (
        <fieldset key={name}>
          <legend>{name}</legend>
          {roles.length > 1 && (
            <select
              className="whole-tier"
              aria-label={`Model for all of ${name}`}
              value={shared(roles.map((r) => choice.roles[r.id] ?? ""))}
              onChange={(e) =>
                set(
                  roles.map((r) => r.id),
                  e.target.value,
                )
              }
            >
              <option value="mixed" disabled hidden>
                Whole tier: mixed
              </option>
              <option value="">Whole tier: default</option>
              {all}
            </select>
          )}
          {roles.map(({ id, writes_code }) => (
            <label key={id}>
              <span>{stageOf(id).name}</span>
              <select value={choice.roles[id] ?? ""} onChange={(e) => set([id], e.target.value)}>
                <option value="">
                  {writes_code ? "Codes" : "Plans"}:{" "}
                  {modelName(writes_code ? choice.codeModel : choice.model)}
                </option>
                {all}
              </select>
            </label>
          ))}
        </fieldset>
      ))}
    </div>
  );
}

/** The one value that all have, or "mixed". */
const shared = (values: string[]) =>
  values.every((v) => v === values[0]) ? (values[0] ?? "") : "mixed";

function tiers({ roles }: Options) {
  const line = PHASES.map((phase, index) => ({
    name: `Tier ${index + 1}: ${phase.name}`,
    roles: roles.filter((r) => STAGES.some((s) => s.node === r.id && s.phase === phase.id)),
  }));
  // The repair agent stands beside the line.
  const beside = roles.filter((r) => !STAGES.some((s) => s.node === r.id));
  return [...line, { name: "Tier 0: Repair", roles: beside }].filter((t) => t.roles.length > 0);
}
