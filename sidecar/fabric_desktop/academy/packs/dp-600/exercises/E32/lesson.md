# Pick the stream in Real-Time hub

Tidewater Ferries runs ticket scanning and engine monitoring on eventstreams, and fleet positions already land in a KQL database. The operations analyst has seven requests on the board, from live gate counts to an Event Hubs feed from the port authority, and opens Real-Time hub to decide where each one starts.

## What you'll do

For seven needs, record where in Real-Time hub you'd find it, the stream or table to use, and the next step.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- All data streams and tables: the stream outputs of running eventstreams and the tables of KQL databases that you can access appear automatically (Real-Time hub overview).
- Microsoft sources: streaming resources from Microsoft services such as Azure Event Hubs and Azure IoT Hub, which you can ingest. Real-Time hub connects such sources to an eventstream, a KQL database or Activator.
- Fabric events, such as workspace item events and capacity overview events, and Azure events, such as Azure Blob Storage events, can be monitored and reacted to.
- Process a stream: open its parent eventstream and add transformations such as Aggregate, Filter or Group by. Analyze a stream: add a KQL Database destination to the eventstream, then query the KQL table. Act: set an alert with a condition and an action.

## Common mistakes

- Trying to run KQL straight against a stream: a stream has to land in a KQL table first, through a KQL Database destination on its eventstream.
- Looking for an Event Hubs namespace among your data streams before anyone connected it: it's under Microsoft sources until it's ingested.
- Mixing up the event groups: workspace item changes are Fabric events, Blob Storage file events are Azure events.
- Expecting to see every stream in the tenant: the hub lists what you can access.

## What this run proves

- You find each need in the right part of Real-Time hub and choose the next step that processes, analyzes or acts on it, as the Real-Time hub overview describes, checked against a model on this PC.

## What it doesn't prove

- That any stream, eventstream, KQL table or alert exists or runs: nothing streams here, and the hub listing is synthetic.
- The transformations, KQL queries or alert conditions themselves.
- The full list of connectors and the exact names of every page in the hub.

## Sources

- [Real-Time hub overview](https://learn.microsoft.com/en-us/fabric/real-time-hub/real-time-hub-overview)
