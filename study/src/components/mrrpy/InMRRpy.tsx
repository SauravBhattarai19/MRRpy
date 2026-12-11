// "In MRRpy": the settings a chapter teaches, as MRRpy itself describes them.
// A server component: settings.json (written by scripts/export_mrrpy.py from
// MRRpy/config_schema.py) is read at build time only and never sent to the browser.
// A setting MRRpy does not have stops the build, so the course cannot drift from the package.

import React from 'react';
import data from '@/data/mrrpy/settings.json';

type Setting = {
  label: string; unit: string; help: string; kind: string; level: string;
  default: unknown; when: string | null; choices: [string, string][] | null; docs: string | null;
};
const SETTINGS = (data as unknown as { version: string; settings: Record<string, Setting> }).settings;
const VERSION = (data as { version: string }).version;
const REPO = 'https://github.com/SauravBhattarai19/MRRpy/blob/main/';

function show(v: unknown): string {
  if (v === null || v === undefined || v === '') return 'blank';
  if (typeof v === 'string') return JSON.stringify(v);
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (Array.isArray(v)) return '[' + v.map(show).join(', ') + ']';
  if (typeof v === 'object') return '{' + Object.entries(v as Record<string, unknown>).map(([k, x]) => `${k}: ${show(x)}`).join(', ') + '}';
  return String(v);
}

export default function InMRRpy({ settings = [], code = [], title, children }: {
  settings?: string[];
  /** repository paths, e.g. 'MRRpy/core/routing/router.py' */
  code?: string[];
  title?: string;
  children?: React.ReactNode;
}) {
  const rows = settings.map((name) => {
    const s = SETTINGS[name];
    if (!s) throw new Error(`<InMRRpy>: MRRpy has no setting ${name}. Re-run study/scripts/export_mrrpy.py, or fix the name.`);
    return [name, s] as const;
  });
  return (
    <aside className="mrrpy-card not-prose my-10 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm" aria-label="In MRRpy">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-200 bg-slate-50 px-5 py-3">
        <h3 className="m-0 text-base font-bold text-slate-900">{title ?? 'In MRRpy'}</h3>
        <span className="text-[12px] text-slate-500">
          settings, defaults and help text from MRRpy {VERSION} ·{' '}
          <a className="text-sky-700 underline" href="https://mrrpy.readthedocs.io/en/latest/" target="_blank" rel="noopener">user manual</a>
        </span>
      </div>

      {rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead>
              <tr className="border-b border-slate-200 text-[11.5px] uppercase tracking-wide text-slate-500">
                <th className="px-5 py-2 font-semibold">Setting</th>
                <th className="px-3 py-2 font-semibold">Default</th>
                <th className="px-5 py-2 font-semibold">What it does</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([name, s]) => (
                <tr key={name} className="border-b border-slate-100 align-top last:border-0">
                  <td className="px-5 py-2.5">
                    {s.docs ? (
                      <a href={s.docs} target="_blank" rel="noopener" className="font-mono text-[12.5px] font-semibold text-sky-800 underline decoration-sky-300 underline-offset-2 hover:decoration-sky-700"
                        title={`${name} in the MRRpy user manual`}>{name}</a>
                    ) : <code className="font-mono text-[12.5px] font-semibold">{name}</code>}
                    <div className="mt-0.5 text-slate-600">{s.label}{s.unit ? ` (${s.unit})` : ''}</div>
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[12.5px] text-slate-800">{show(s.default)}</td>
                  <td className="px-5 py-2.5 text-slate-700">
                    {s.help}
                    {s.choices && (
                      <ul className="mt-1 list-none space-y-0.5 p-0 text-[12.5px] text-slate-600">
                        {s.choices.map(([v, l]) => (
                          <li key={v}><code className="font-mono text-slate-800">{v}</code>{l !== v ? ` ${l.replace(new RegExp('^' + v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*'), '')}` : ''}</li>
                        ))}
                      </ul>
                    )}
                    {s.when && <div className="mt-1 text-[12px] text-slate-500">Matters only when {s.when}.</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {children && <div className="mrrpy-card-body border-t border-slate-200 px-5 py-3">{children}</div>}

      {code.length > 0 && (
        <div className="border-t border-slate-200 px-5 py-3 text-[12.5px] text-slate-600">
          <span className="font-semibold text-slate-700">The code: </span>
          {code.map((p, k) => (
            <React.Fragment key={p}>
              {k > 0 && ' · '}
              <a href={REPO + p} target="_blank" rel="noopener" className="font-mono text-sky-800 underline decoration-sky-300 underline-offset-2">{p.replace(/^MRRpy\//, '')}</a>
            </React.Fragment>
          ))}
        </div>
      )}
    </aside>
  );
}
