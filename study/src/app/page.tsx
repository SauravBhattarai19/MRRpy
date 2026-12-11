import Link from 'next/link';

const CHAPTERS = [
  {
    num: '0',
    slug: '00-overview',
    title: 'Start Here: How MRRpy Works',
    desc: 'The whole model on one page: from a map of the ground to a flood at the outlet, and the six things MRRpy does in every time step.',
    tags: ['overview', 'one time step', 'rain to river'],
    status: 'ready',
  },
  {
    num: 1,
    slug: '01-dem-flow-direction',
    title: 'Digital Elevation Models & Flow Direction',
    desc: 'What a DEM is, D8 steepest-descent routing, flow accumulation, and pit filling.',
    tags: ['DEM', 'D8', 'flow direction'],
    status: 'ready',
  },
  {
    num: 2,
    slug: '02-watershed-delineation',
    title: 'Watershed Delineation',
    desc: 'Automatically extract catchment boundaries and stream networks from any DEM.',
    tags: ['watershed', 'stream network', 'pour point'],
    status: 'ready',
  },
  {
    num: 3,
    slug: '03-rainfall-runoff',
    title: 'Rainfall–Runoff Generation',
    desc: 'The Variable Source Area model, Green-Ampt infiltration, impervious shedding, and the satellite pipeline that derives every parameter.',
    tags: ['VSA', 'Green-Ampt', 'SERVES/GEE'],
    status: 'ready',
  },
  {
    num: '3b',
    slug: '03b-d8-tree',
    title: 'Interlude: The D8 Tree',
    desc: 'How a grid of flow arrows becomes a tree, why MRRpy sorts cells by flow accumulation into one list with ds_idx, and the three ways its routing schemes walk that tree.',
    tags: ['D8 tree', 'topological order', 'ds_idx', 'scatter_add', 'tree solve'],
    status: 'ready',
  },
  {
    num: 4,
    slug: '04-kinematic-wave',
    title: 'The Kinematic Wave',
    desc: 'Every cell is a bucket and Manning decides how much leaves. Wave speed, the Courant number, and why the grid smears a flood, all run on MRRpy\'s own router.',
    tags: ['routing', 'kinematic wave', 'Manning', 'Courant number'],
    status: 'ready',
  },
  {
    num: 5,
    slug: '05-diffusive-wave',
    title: 'The Diffusion Wave',
    desc: 'Water that feels what lies downstream: backwater, floods that spread on flat ground, and Muskingum–Cunge, the cheap way to spread, with its limit on flat rivers.',
    tags: ['diffusion wave', 'backwater', 'Muskingum–Cunge'],
    status: 'ready',
  },
  {
    num: 6,
    slug: '06-semi-implicit-routing',
    title: 'Solving the Diffusion Wave',
    desc: 'Look ahead, not back: implicit steps, conductances and Picard iteration, and the two sweeps that solve a whole D8 tree at once, so a step can last minutes instead of seconds.',
    tags: ['implicit', 'Picard', 'tree solve', 'step length'],
    status: 'ready',
  },
  {
    num: 7,
    slug: '07-hand',
    title: 'HAND: Flood Maps from a Rating Curve',
    desc: 'From discharge to flood depth for every river at once: height above the nearest drainage, least-cost flow paths on the DEM as it is, synthetic rating curves, and where HAND fails.',
    tags: ['HAND', 'inundation', 'rating curve', 'flood maps'],
    status: 'ready',
  },
];

export default function HomePage() {
  return (
    <div className="max-w-4xl mx-auto">
      {/* Hero */}
      <div className="mb-14">
        <div className="inline-block bg-sky-100 text-sky-700 text-xs font-semibold uppercase tracking-widest px-3 py-1 rounded-full mb-4">
          MRRpy
        </div>
        <h1 className="text-5xl font-extrabold tracking-tight text-slate-900 leading-tight mb-4">
          Learn Hydrology<br />and Hydrodynamics
        </h1>
        <p className="text-xl text-slate-500 max-w-2xl leading-relaxed">
          How rain becomes a flood, one step at a time. Every picture in this course
          runs the equations of MRRpy, the open-source rainfall–runoff and routing model,
          in your browser. Nothing to install.
        </p>
        <Link href="/chapter/00-overview"
          className="inline-flex mt-6 items-center gap-2 rounded-xl bg-sky-600 hover:bg-sky-700 text-white px-5 py-3 text-sm font-semibold transition-colors">
          Start here: the whole model on one page →
        </Link>
      </div>

      {/* Chapter cards */}
      <div className="space-y-4">
        <h2 className="text-xs font-semibold uppercase tracking-widest text-slate-400 mb-3">
          Chapters
        </h2>
        {CHAPTERS.map(ch => (
          <div key={ch.num}
            className={`group rounded-2xl border p-6 transition-all ${
              ch.status === 'ready'
                ? 'bg-white border-slate-200 hover:border-sky-300 hover:shadow-md cursor-pointer'
                : 'bg-slate-50 border-slate-100 opacity-60'
            }`}
          >
            {ch.status === 'ready' ? (
              <Link href={`/chapter/${ch.slug}`} className="block">
                <ChapterCard ch={ch} />
              </Link>
            ) : (
              <ChapterCard ch={ch} />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function ChapterCard({ ch }: { ch: typeof CHAPTERS[0] }) {
  return (
    <div className="flex items-start gap-5">
      <div className="flex-shrink-0 w-12 h-12 rounded-xl bg-sky-600 text-white flex items-center justify-center font-bold text-lg">
        {ch.num}
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-3 mb-1">
          <h3 className="font-semibold text-slate-900 text-lg leading-tight">{ch.title}</h3>
          {ch.status === 'coming-soon' && (
            <span className="text-xs bg-slate-200 text-slate-500 px-2 py-0.5 rounded-full font-medium">
              Soon
            </span>
          )}
          {ch.status === 'ready' && (
            <span className="text-xs bg-emerald-100 text-emerald-700 px-2 py-0.5 rounded-full font-medium">
              Ready
            </span>
          )}
        </div>
        <p className="text-slate-500 text-sm leading-relaxed mb-3">{ch.desc}</p>
        <div className="flex gap-2 flex-wrap">
          {ch.tags.map(t => (
            <span key={t} className="text-xs bg-sky-50 text-sky-700 border border-sky-100 px-2 py-0.5 rounded-full">
              {t}
            </span>
          ))}
        </div>
      </div>
      {ch.status === 'ready' && (
        <div className="flex-shrink-0 text-sky-400 group-hover:text-sky-600 group-hover:translate-x-1 transition-all text-xl">
          →
        </div>
      )}
    </div>
  );
}
