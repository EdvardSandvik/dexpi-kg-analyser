Neo4j import files written by dexpi-kg-analyser.

Run the import in this folder against an empty or non-existent database:

  neo4j-admin database import full neo4j --multiline-fields=true --nodes=nodes_ActuatingFunction.csv --nodes=nodes_ActuatingSystem.csv --nodes=nodes_ActuatingSystemComponent.csv --nodes=nodes_DexpiModel.csv --nodes=nodes_Equipment.csv --nodes=nodes_InstrumentationLoopFunction.csv --nodes=nodes_MeasuringSystem.csv --nodes=nodes_MeasuringSystemComponent.csv --nodes=nodes_MetaData.csv --nodes=nodes_Nozzle.csv --nodes=nodes_Pipe.csv --nodes=nodes_PipingComponent.csv --nodes=nodes_PipingNetworkSegment.csv --nodes=nodes_PipingNetworkSystem.csv --nodes=nodes_PipingNode.csv --nodes=nodes_PlantStructureItem.csv --nodes=nodes_ProcessInstrumentationFunction.csv --nodes=nodes_ProcessSignalGeneratingFunction.csv --nodes=nodes_SignalConveyingFunction.csv --nodes=nodes_SignalOffPageConnector.csv --nodes=nodes_SourceDocument.csv --relationships=rels_ASSOCIATED_WITH.csv --relationships=rels_CONNECTED_TO.csv --relationships=rels_FLOWS_TO.csv --relationships=rels_FULFILLED_BY.csv --relationships=rels_HAS_ACTUATING_FUNCTION.csv --relationships=rels_HAS_ITEM.csv --relationships=rels_HAS_LOGICAL_END.csv --relationships=rels_HAS_LOGICAL_START.csv --relationships=rels_HAS_METADATA.csv --relationships=rels_HAS_MODEL.csv --relationships=rels_HAS_NODE.csv --relationships=rels_HAS_NOZZLE.csv --relationships=rels_HAS_PIPE.csv --relationships=rels_HAS_PLANT_ITEM.csv --relationships=rels_HAS_SEGMENT.csv --relationships=rels_HAS_SIGNAL_CONNECTOR.csv --relationships=rels_HAS_SIGNAL_CONVEYING_FUNCTION.csv --relationships=rels_HAS_SIGNAL_GENERATING_FUNCTION.csv --relationships=rels_HAS_SOURCE_ITEM.csv --relationships=rels_HAS_SOURCE_NODE.csv --relationships=rels_HAS_SYSTEM_COMPONENT.csv --relationships=rels_HAS_TARGET_ITEM.csv --relationships=rels_HAS_TARGET_NODE.csv --relationships=rels_INCLUDES_FUNCTION.csv --relationships=rels_REFERS_TO.csv

neo4j-admin writes the file import.report to the current folder. If the user that runs
it may not write to this folder, the import fails: add --report-file=<path> with a path
that user can write to. To replace a database that already holds data, add
--overwrite-destination=true; this deletes the data in that database.

On a system with a POSIX shell, 'sh import.sh [database name]' runs the same command,
with the report in a temporary file whose path it prints.
The files nodes_<Label>.csv hold the nodes and rels_<TYPE>.csv the relationships. The
first line of each file is its header. manifest.json holds the licence and version
metadata and the counts of nodes and relationships.
