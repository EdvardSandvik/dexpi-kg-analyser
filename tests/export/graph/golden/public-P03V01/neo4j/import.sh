#!/bin/sh
# Bulk import into an empty or non-existent database (neo4j-admin database import full).
# Usage: sh import.sh [database name]
set -eu
cd "$(dirname "$0")"
neo4j-admin database import full "${1:-neo4j}" \
  --multiline-fields=true \
  --nodes=nodes_DexpiModel.csv \
  --nodes=nodes_Equipment.csv \
  --nodes=nodes_Nozzle.csv \
  --nodes=nodes_Pipe.csv \
  --nodes=nodes_PipingNetworkSegment.csv \
  --nodes=nodes_PipingNetworkSystem.csv \
  --nodes=nodes_PipingNode.csv \
  --nodes=nodes_SourceDocument.csv \
  --relationships=rels_CONNECTED_TO.csv \
  --relationships=rels_FLOWS_TO.csv \
  --relationships=rels_HAS_MODEL.csv \
  --relationships=rels_HAS_NODE.csv \
  --relationships=rels_HAS_NOZZLE.csv \
  --relationships=rels_HAS_PIPE.csv \
  --relationships=rels_HAS_PLANT_ITEM.csv \
  --relationships=rels_HAS_SEGMENT.csv \
  --relationships=rels_HAS_SOURCE_ITEM.csv \
  --relationships=rels_HAS_SOURCE_NODE.csv
