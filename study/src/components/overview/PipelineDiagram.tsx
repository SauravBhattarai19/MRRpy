'use client';

// Start here — the whole of MRRpy on one picture: what it does once, what it repeats every
// time step, and what it draws at the end. Each box links to the chapter that explains it.

import React from 'react';
import Link from 'next/link';

type Box = { n: string; title: string; what: string; href: string; ch: string; col: string };

const ONCE: Box[] = [
  { n: '1', title: 'Ground', what: 'a map of heights (DEM)', href: '/chapter/01-dem-flow-direction', ch: 'Ch 1', col: '#8B6B4A' },
  { n: '2', title: 'Flow arrows', what: 'fill pits; each cell points downhill (D8)', href: '/chapter/01-dem-flow-direction', ch: 'Ch 1', col: '#8B6B4A' },
  { n: '3', title: 'Watershed', what: 'every cell that drains to your outlet', href: '/chapter/02-watershed-delineation', ch: 'Ch 2', col: '#8B6B4A' },
  { n: '4', title: 'One list', what: 'cells sorted upstream first: a tree', href: '/chapter/03b-d8-tree', ch: 'Interlude', col: '#8B6B4A' },
];
const STEP: Box[] = [
  { n: 'a', title: 'Rain', what: 'how much falls on each cell now', href: '/chapter/03-rainfall-runoff', ch: 'Ch 3', col: '#56B4E9' },
  { n: 'b', title: 'Runoff', what: 'the soil keeps some; the rest runs off', href: '/chapter/03-rainfall-runoff', ch: 'Ch 3', col: '#009E73' },
  { n: 'c', title: 'Outflow', what: 'how much leaves each cell (Manning)', href: '/chapter/04-kinematic-wave', ch: 'Ch 4–6', col: '#D55E00' },
  { n: 'd', title: 'Move', what: 'hand it to the cell downstream', href: '/chapter/04-kinematic-wave', ch: 'Ch 4', col: '#CC79A7' },
  { n: 'e', title: 'Keep', what: 'water in = water out + water stored', href: '/chapter/04-kinematic-wave', ch: 'Ch 4', col: '#0072B2' },
  { n: 'f', title: 'Record', what: 'the flow at the outlet: a hydrograph', href: '/chapter/04-kinematic-wave', ch: 'Ch 4', col: '#1F2430' },
];
const AFTER: Box[] = [
  { n: '5', title: 'Flood map', what: 'turn river flow into depth on the map', href: '/chapter/07-hand', ch: 'Ch 7', col: '#0072B2' },
];

function Card({ b, w }: { b: Box; w: string }) {
  return (
    <Link href={b.href} className={`group block rounded-xl border border-slate-200 bg-white hover:border-sky-400 hover:shadow-md transition-all px-3 py-2.5 ${w}`}>
      <div className="flex items-center gap-2">
        <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[12px] font-bold text-white" style={{ background: b.col }}>{b.n}</span>
        <span className="font-semibold text-[14px] text-slate-900">{b.title}</span>
        <span className="ml-auto text-[11px] text-sky-700 group-hover:underline">{b.ch}</span>
      </div>
      <div className="mt-1 text-[12.5px] leading-snug text-slate-600">{b.what}</div>
    </Link>
  );
}

const Arrow = ({ down = false }: { down?: boolean }) => (
  <div className={`flex items-center justify-center text-slate-400 ${down ? 'py-1' : 'px-0.5'}`} aria-hidden="true">{down ? '↓' : '→'}</div>
);

export default function PipelineDiagram() {
  return (
    <figure className="not-prose my-8 rounded-2xl border border-slate-200 bg-white shadow-xl overflow-hidden font-sans">
      <figcaption className="bg-gradient-to-r from-sky-700 to-blue-900 px-6 py-4">
        <h3 className="text-white font-bold text-lg tracking-tight">MRRpy, from rain to river</h3>
        <p className="text-sky-200 text-sm mt-0.5">Four things once, six things every time step, one thing at the end. Click a box to open its chapter.</p>
      </figcaption>
      <div className="p-5 space-y-3">
        <section aria-label="Once, before the storm">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">Once, before the storm</div>
          <div className="flex flex-col md:flex-row md:items-stretch gap-1.5">
            {ONCE.map((b, k) => (
              <React.Fragment key={b.n}>
                {k > 0 && <Arrow />}
                <Card b={b} w="md:flex-1" />
              </React.Fragment>
            ))}
          </div>
        </section>
        <Arrow down />
        <section aria-label="Every time step, repeated until the end of the run" className="rounded-xl border-2 border-dashed border-sky-300 bg-sky-50/60 p-3">
          <div className="flex items-center text-[11px] font-semibold uppercase tracking-wide text-sky-800 mb-1.5">
            Every time step Δt (seconds to minutes), repeated until the run ends
            <span className="ml-auto normal-case font-normal text-sky-700">↻ back to a with the new water</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            {STEP.map((b) => <Card key={b.n} b={b} w="" />)}
          </div>
        </section>
        <Arrow down />
        <section aria-label="After the run">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">After the run</div>
          <div className="flex flex-col md:flex-row gap-1.5">
            {AFTER.map((b) => <Card key={b.n} b={b} w="md:w-1/3" />)}
            <div className="md:flex-1 rounded-xl bg-slate-50 px-3 py-2.5 text-[12.5px] text-slate-600">
              Files in your output folder: <code>hydrograph.csv</code> (the outlet flow), <code>run.log</code>, a mass balance that must close, and maps if you asked for them.
            </div>
          </div>
        </section>
      </div>
    </figure>
  );
}
