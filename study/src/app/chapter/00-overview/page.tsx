import ChapterContent from '../../../content/00-overview.mdx';
import Link from 'next/link';

export const metadata = {
  title: 'Start Here — How MRRpy Works | MRRpy: Learn Hydrology and Hydrodynamics',
};

export default function Overview() {
  return (
    <article className="chapter-body">
      <div className="not-prose flex items-center gap-2 text-sm text-slate-400 mb-8">
        <Link href="/" className="hover:text-sky-600 transition-colors">Chapters</Link>
        <span>›</span>
        <span className="text-slate-600">Start here</span>
      </div>

      <ChapterContent />

      <div className="not-prose mt-16 pt-8 border-t border-slate-200 flex justify-between">
        <div />
        <Link
          href="/chapter/01-dem-flow-direction"
          className="flex items-center gap-2 rounded-xl bg-sky-600 hover:bg-sky-700 text-white px-5 py-3 text-sm font-semibold transition-colors"
        >
          Chapter 1 — DEMs & Flow Direction →
        </Link>
      </div>
    </article>
  );
}
