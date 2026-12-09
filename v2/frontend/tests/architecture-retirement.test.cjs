const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');

const root = path.resolve(__dirname, '../src');

test('the client has no calls to retired text inference or score endpoints', () => {
  const client = fs.readFileSync(path.join(root, 'api/client.ts'), 'utf8');
  for (const route of ['catalyst-preview', '/evidence/interpretations', '/evidence/text-factors',
    '/evidence/text-factor-comparison', '/evidence/shadow-score', '/evidence/text-scores/history']) {
    assert.ok(!client.includes(route), route);
  }
  assert.ok(!client.includes('function reviewEvidenceRelation('));
  for (const retiredType of ['EvidenceCatalystPreviewDraft', 'EvidenceCatalystEffect',
    'EvidenceCatalystPreviewData', 'TextInterpretationSnapshot', 'TextInterpretationListData',
    'TextFactorPreviewItem', 'TextFactorPreviewData', 'TextFactorComparisonItem',
    'TextFactorComparisonData', 'TextEvidenceShadowScore', 'TextEvidenceScoreHistoryPoint',
    'TextEvidenceScoreHistoryData']) {
    assert.ok(!client.includes(`export interface ${retiredType} `), retiredType);
  }
  assert.ok(client.includes('/object-graph/target-impacts'));
  assert.ok(client.includes('/evidence/knowledge-patch-rollback'));
});

test('the evidence workspace uses standard impacts, not legacy review and catalyst inference', () => {
  const workspace = fs.readFileSync(path.join(root, 'components/admin/EvidenceWorkspace.tsx'), 'utf8');
  assert.ok(workspace.includes('StandardEvidencePanel'));
  for (const name of ['EvidenceReviewPanel', 'EvidenceInterpretationPanel', 'EvidenceCatalystPreviewPanel']) {
    assert.ok(!workspace.includes(name), name);
  }
  for (const name of ['EvidenceKnowledgePatchPanel', 'EvidenceVaultLintPanel', 'ObsidianSourcePreviewPanel']) {
    assert.ok(workspace.includes(name), name);
  }
});
