import type { MDXComponents } from 'mdx/types';
import Link from 'next/link';
import DEMFlowWidget    from './src/components/dem/DEMFlowWidget';
import DEM3DWidget      from './src/components/dem/DEM3DWidget';
import FlowAccumWidget  from './src/components/dem/FlowAccumWidget';
import PitFillWidget    from './src/components/dem/PitFillWidget';
import SlopeCalcWidget  from './src/components/dem/SlopeCalcWidget';
import FlowDirTeachWidget from './src/components/dem/FlowDirTeachWidget';
import PitTeachWidget   from './src/components/dem/PitTeachWidget';
import TopoAccumWidget  from './src/components/dem/TopoAccumWidget';
import WatershedConceptWidget from './src/components/watershed/WatershedConceptWidget';
import BFSDelineateWidget     from './src/components/watershed/BFSDelineateWidget';
import CatchmentMapWidget     from './src/components/watershed/CatchmentMapWidget';
import WatershedExploreWidget from './src/components/watershed/WatershedExploreWidget';
import DunneHortonWidget      from './src/components/runoff/DunneHortonWidget';
import CallOrderDiagram       from './src/components/runoff/CallOrderDiagram';
import SatelliteChainWidget   from './src/components/runoff/SatelliteChainWidget';
import VSAEquationBuilderWidget from './src/components/runoff/VSAEquationBuilderWidget';
import VSAMapWidget           from './src/components/runoff/VSAMapWidget';
import GreenAmptWidget        from './src/components/runoff/GreenAmptWidget';
import RunoffDecompositionWidget from './src/components/runoff/RunoffDecompositionWidget';
import PerPolygonVSAWidget    from './src/components/runoff/PerPolygonVSAWidget';
import HandStageWidget        from './src/components/flood/HandStageWidget';
import Hand3DWidget           from './src/components/flood/Hand3DWidget';
import LeastCostWidget        from './src/components/flood/LeastCostWidget';
import CarveBedWidget         from './src/components/flood/CarveBedWidget';
import ReachWidget            from './src/components/flood/ReachWidget';
import RatingCurveWidget      from './src/components/flood/RatingCurveWidget';
import LevelsWidget           from './src/components/flood/LevelsWidget';
import SlotWidget             from './src/components/flood/SlotWidget';
import GorgeWidget            from './src/components/flood/GorgeWidget';
import GridToTreeWidget       from './src/components/tree/GridToTreeWidget';
import Tree3DWidget           from './src/components/tree/Tree3DWidget';
import FlattenOrderWidget     from './src/components/tree/FlattenOrderWidget';
import ThreeWalksWidget       from './src/components/tree/ThreeWalksWidget';
import LevelScheduleWidget    from './src/components/tree/LevelScheduleWidget';
import InMRRpy                from './src/components/mrrpy/InMRRpy';
import PipelineDiagram        from './src/components/overview/PipelineDiagram';
import OneStepWidget          from './src/components/overview/OneStepWidget';
import River3DWidget          from './src/components/route/River3DWidget';
import BucketWidget           from './src/components/route/BucketWidget';
import ManningWidget          from './src/components/route/ManningWidget';
import CelerityWidget         from './src/components/route/CelerityWidget';
import RiverLab               from './src/components/route/RiverLab';
import CourantWidget          from './src/components/route/CourantWidget';
import SmearWidget            from './src/components/route/SmearWidget';
import SafetyWidget           from './src/components/route/SafetyWidget';
import ForcesWidget           from './src/components/route/ForcesWidget';
import BackwaterWidget        from './src/components/route/BackwaterWidget';
import SpreadWidget           from './src/components/route/SpreadWidget';
import MuskingumWidget        from './src/components/route/MuskingumWidget';
import TwoTankWidget          from './src/components/route/TwoTankWidget';
import PicardWidget           from './src/components/route/PicardWidget';
import TreeSolveWidget        from './src/components/route/TreeSolveWidget';
import BigStepWidget          from './src/components/route/BigStepWidget';

export function useMDXComponents(components: MDXComponents): MDXComponents {
  return {
    DEMFlowWidget,
    DEM3DWidget,
    FlowAccumWidget,
    PitFillWidget,
    SlopeCalcWidget,
    FlowDirTeachWidget,
    PitTeachWidget,
    TopoAccumWidget,
    WatershedConceptWidget,
    BFSDelineateWidget,
    CatchmentMapWidget,
    WatershedExploreWidget,
    DunneHortonWidget,
    CallOrderDiagram,
    SatelliteChainWidget,
    VSAEquationBuilderWidget,
    VSAMapWidget,
    GreenAmptWidget,
    RunoffDecompositionWidget,
    PerPolygonVSAWidget,
    HandStageWidget,
    Hand3DWidget,
    LeastCostWidget,
    CarveBedWidget,
    ReachWidget,
    RatingCurveWidget,
    LevelsWidget,
    SlotWidget,
    GorgeWidget,
    GridToTreeWidget,
    Tree3DWidget,
    FlattenOrderWidget,
    ThreeWalksWidget,
    LevelScheduleWidget,
    InMRRpy,
    PipelineDiagram,
    OneStepWidget,
    River3DWidget,
    BucketWidget,
    ManningWidget,
    CelerityWidget,
    RiverLab,
    CourantWidget,
    SmearWidget,
    SafetyWidget,
    ForcesWidget,
    BackwaterWidget,
    SpreadWidget,
    MuskingumWidget,
    TwoTankWidget,
    PicardWidget,
    TreeSolveWidget,
    BigStepWidget,
    // internal links go through next/link so they keep the GitHub Pages base path
    a: ({ href = '', children, ...props }) =>
      href.startsWith('/') ? <Link href={href} {...props}>{children}</Link> : <a href={href} {...props}>{children}</a>,
    ...components,
  };
}
