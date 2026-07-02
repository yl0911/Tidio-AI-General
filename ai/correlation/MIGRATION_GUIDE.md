# Correlation Pipeline Migration Guide

This document describes how to complete the migration of correlation step files
from the original Tidio-AI-master project to the generalized Tidio-AI-General project.

## Files Already Created (Phase 4)

### Completed Files
- `ai/correlation/__init__.py` - Package exports
- `ai/correlation/orchestrator.py` - Generalized (BaseConnector instead of TidioAPIClient)
- `ai/correlation/queue.py` - Copied as-is from source
- `ai/correlation/step_tracker.py` - Copied as-is from source
- `ai/correlation/steps/step00_sync/conversation_sync.py` - Generalized (uses BaseConnector)
- `ai/correlation/steps/step09_enrichment/visitor_enrichment.py` - Generalized (uses BaseConnector)

### Step __init__.py Stubs Created
All step directories have empty `__init__.py` files:
- `step00_sync/`, `step01_filtering/`, `step02_extraction/`
- `step03_cleaning/`, `step05_metadata/`, `step06_deduplication/`
- `step08_tagging/`, `step09_enrichment/`, `step10_intelligence/`, `step11_profile/`

## Files to Copy from Source

The following step files need to be copied from the source project.
They primarily use AI client and DB (no direct Tidio API dependencies),
so they can be copied with minimal import path changes.

### Source: `D:\yl\project\Tidio-AI-master\tidio\ai\correlation\steps\`

#### step01_filtering/
```bash
cp tidio/ai/correlation/steps/step01_filtering/deduplication.py ai/correlation/steps/step01_filtering/
```
- No import changes needed (uses only core.logging and core.db.helpers)

#### step02_extraction/
```bash
cp tidio/ai/correlation/steps/step02_extraction/extraction.py ai/correlation/steps/step02_extraction/
```
- Copy prompts/ and schemas/ directories as-is

#### step03_cleaning/
```bash
cp tidio/ai/correlation/steps/step03_cleaning/cleaning.py ai/correlation/steps/step03_cleaning/
```
- Copy prompts/ and schemas/ directories as-is

#### step05_metadata/
```bash
cp tidio/ai/correlation/steps/step05_metadata/metadata.py ai/correlation/steps/step05_metadata/
```
- Copy prompts/ directory as-is

#### step06_deduplication/
```bash
cp tidio/ai/correlation/steps/step06_deduplication/embedding_deduplicator.py ai/correlation/steps/step06_deduplication/
cp tidio/ai/correlation/steps/step06_deduplication/hybrid_deduplication.py ai/correlation/steps/step06_deduplication/
```
- Copy prompts/ and schemas/ directories as-is

#### step08_tagging/
```bash
cp tidio/ai/correlation/steps/step08_tagging/correlation_tag_manager.py ai/correlation/steps/step08_tagging/
```
- Copy schemas/ directory as-is

#### step10_intelligence/
```bash
cp tidio/ai/correlation/steps/step10_intelligence/visitor_intelligence.py ai/correlation/steps/step10_intelligence/
```
- Copy prompts/ and schemas/ directories as-is

#### step11_profile/
```bash
cp tidio/ai/correlation/steps/step11_profile/visitor_profile_manager.py ai/correlation/steps/step11_profile/
```

## Import Changes Required

After copying, the following import patterns need to be updated:

| Original Import | New Import |
|---|---|
| `from ...core.logging import log` | No change (same path depth) |
| `from ...core.db.helpers import ...` | No change (same path depth) |
| `from ...tidioapi.web.client import TidioAPIClient` | Remove or replace with `from ...connectors.base import BaseConnector` |
| `from ...tidioapi.web.tag_sync import TidioTagSync` | Remove (replaced by connector.sync_tags()) |

## Key Architecture Changes

1. **TidioAPIClient -> BaseConnector**: The correlation orchestrator now accepts
   any `BaseConnector` instead of the Tidio-specific `TidioAPIClient`.

2. **Tag Sync**: Instead of `TidioTagSync`, tag syncing is done via
   `connector.sync_tags(visitor_id, tags)` which each connector can implement.

3. **Visitor Enrichment**: Instead of direct Tidio API calls, enrichment uses
   `connector.fetch_visitor_info(visitor_id)` which returns a `VisitorInfo` object.

4. **Conversation Sync**: Step 0 now uses `connector.fetch_messages(visitor_id)`
   instead of `api_client.fetch_visitor_info()` to get conversation data.