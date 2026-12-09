import type {GraphNode} from '../../api/workbench';
import type {ImpactMark} from './semantics';

// Coordinates express layout only; they never create or infer business edges.
export function positionNodes(nodes: GraphNode[], layered: boolean, flat = false) {
  const sorted = [...nodes].sort((a,b) => a.id.localeCompare(b.id));
  const layers = [...new Set(sorted.map(n => n.layer ?? -1))].sort((a,b)=>a-b);
  const groups = layers.map(layer => sorted.filter(n => (n.layer ?? -1) === layer));
  return sorted.map((node, i) => {
    if (layered) {
      const l = layers.indexOf(node.layer ?? -1), group = groups[l], index = group.indexOf(node), columns = Math.ceil(Math.sqrt(group.length));
      return {...node, x: flat ? l*260 : ((index%columns)-(columns-1)/2)*65,
        y: flat ? (index-(group.length-1)/2)*42 : ((layers.length-1)/2-l)*150,
        z: flat ? 0 : (Math.floor(index/columns)-(Math.ceil(group.length/columns)-1)/2)*65};
    }
    const y = 1-2*(i+.5)/Math.max(nodes.length,1), r=Math.sqrt(1-y*y), angle=i*Math.PI*(3-Math.sqrt(5));
    return {...node, x: flat ? 200*Math.cos(i*2*Math.PI/nodes.length) : 160*r*Math.cos(angle),
      y: flat ? 200*Math.sin(i*2*Math.PI/nodes.length) : 160*y, z: flat ? 0 : 160*r*Math.sin(angle)};
  });
}

export function nodeColor(node: GraphNode, selected: string, highlights: Map<string,ImpactMark>, newsMode=false) {
  return highlights.get(node.id)?.color || (newsMode ? '#b1bac2' : node.id===selected ? '#ca7b08' : node.kind==='structure' ? '#8c949a' : node.terminal ? '#6550a1' : '#5187a5');
}
