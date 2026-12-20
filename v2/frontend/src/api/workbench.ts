export interface DomainExposureItem {
  domain_id: string;
  domain_name: string;
  node_id: string;
  node_name: string;
  exposure_weight: number | null;
  exposure_tier: 'core' | 'partial' | 'concept' | string | null;
  basis?: string | null;
}

export interface GraphNode {
  id: string;
  object_id: string | null;
  name: string;
  definition: string;
  kind: string;
  terminal: boolean;
  node_id?: string;
  layer?: number | null;
  layer_name?: string;
  binding_status?: string;
  exposure_weight?: number | null;
  exposure_tier?: 'core' | 'partial' | 'concept' | string | null;
  domain_exposures?: DomainExposureItem[];
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  kind: string;
  mechanism: string;
  condition: string;
  role_type?: string | null;
  polarity?: number | null;
  lag?: string | null;
}
export interface ArticleRecord {run_key: string; title: string; published_at: string; screening_status: string; related_count: number; unknown_count: number}
export interface WorkbenchGraph {
  nodes: GraphNode[]; edges: GraphEdge[];
  chains: Array<{domain_id: string; config_hash: string | null; status: string; reason?: string;
    nodes: GraphNode[]; edges: GraphEdge[]; missing_edge_count: number}>;
  bindings: Array<{domain_id: string; node_id: string; object_id: string; config_hash: string}>;
  network_id: string | null; revision: number | null; scope: string; bindings_recorded: boolean; as_of: string;
  article: null | {run_key: string; screening_status: string; news: {title: string; summary: string; content: string; published_at: string} | null;
    objects: Array<{object_id: string; object_name: string; status: string; groups: Array<{direction: string; path: string; condition: string}>}>};
}
export async function readWorkbench<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v2/workbench/${path}`, {signal});
  if (!response.ok) throw new Error(`读取失败 (${response.status})：${await response.text()}`);
  return response.json();
}
