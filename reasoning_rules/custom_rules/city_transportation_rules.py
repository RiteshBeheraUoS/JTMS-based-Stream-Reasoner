from rdflib import Graph, RDF, URIRef, Namespace, Literal, XSD
from datetime import timedelta

EX = Namespace("http://example.org/transit#")


# def rule_transit_vehicle_stop(graph: Graph):
#     """Materialise a time-independent convenience fact for an active reading.
#
#     Its justification includes the observation's timestamp.  Therefore it is
#     automatically retracted with the observation when the stream window moves.
#     """
#     out = set()
#     # A vehicle-stop fact is supported only while all three source triples exist.
#     for observation, vehicle in graph.subject_objects(EX.observedVehicle):
#         for stop in graph.objects(observation, EX.atStop):
#             for event_time in graph.objects(observation, EX.atTime):
#                 antecedents = {
#                     (observation, EX.observedVehicle, vehicle),
#                     (observation, EX.atStop, stop),
#                     (observation, EX.atTime, event_time),
#                 }
#                 out.add(((vehicle, EX.reportedAtStop, stop), frozenset(antecedents)))
#     return out

def materialise_stop_connections(graph: Graph):
    """
    Materialise static next-stop connections from PlannedSegment data.

    The stop is the subject of the resulting relationship:

        StopCentral
            -> hasNextStopConnection
            -> Connection

    The connection stores:
        - line
        - destination stop
        - duration
    """
    out = set()

    for segment in graph.subjects(RDF.type, EX.PlannedSegment):

        lines = list(graph.objects(segment, EX.onLine))
        from_stops = list(graph.objects(segment, EX.fromStop))
        to_stops = list(graph.objects(segment, EX.toStop))
        durations = list(graph.objects(segment, EX.duration))

        for line in lines:
            for from_stop in from_stops:
                for to_stop in to_stops:
                    for duration in durations:
                        connection = URIRef(f"{segment}_connection")

                        antecedents = frozenset({
                            (segment, RDF.type, EX.PlannedSegment),
                            (segment, EX.onLine, line),
                            (segment, EX.fromStop, from_stop),
                            (segment, EX.toStop, to_stop),
                            (segment, EX.duration, duration),
                        })

                        out.add(((from_stop, EX.hasNextStopConnection, connection), antecedents))
                        out.add(((connection, RDF.type, EX.StopConnection), antecedents))
                        out.add(((connection, EX.onLine, line), antecedents))
                        out.add(((connection, EX.toStop, to_stop), antecedents))
                        out.add(((connection, EX.duration, duration), antecedents))

    return out
    # for segment in graph.subjects(RDF.type, EX.PlannedSegment):
    #
    #     lines = list(graph.objects(segment, EX.onLine))
    #     from_stops = list(graph.objects(segment, EX.fromStop))
    #     to_stops = list(graph.objects(segment, EX.toStop))
    #     durations = list(graph.objects(segment, EX.duration))
    #
    #     for line in lines:
    #         for from_stop in from_stops:
    #             for to_stop in to_stops:
    #                 for duration in durations:
    #
    #                     connection = URIRef(f"{segment}_connection")                 # blank node to store connections for various lines
    #
    #                     graph.add((from_stop, EX.hasNextStopConnection, connection))
    #                     graph.add((connection, RDF.type, EX.StopConnection))
    #                     graph.add((connection, EX.onLine,line))
    #                     graph.add((connection, EX.toStop, to_stop))
    #                     graph.add((connection, EX.duration, duration))

def rule_transit_active_vehicle(graph: Graph):
    """Materialise that a vehicle is currently active.

                        OBSERVATION
                             │
                ┌────────────┼────────────┐
                │            │            │
           observedVehicle  atStop       atTime
                │            │            │
                └────────────┼────────────┘
                             │
                             ▼
                  ┌─────────────────────┐
                  │ Active Vehicle Rule │
                  └─────────────────────┘
                             │
                             ▼
                  Vehicle₁ isActive true
                             │
                      Justification J₁
                             │
             ┌───────────────┴────────────────┐
             │                                │
             ▼                                ▼
        Disability Rule                Line/Connection Rule
             │                                │
             ▼                                ├── assignedLine
        Vehicle₁                           ├── hasNextStopConnection
        isDisabilitySupported true         ├── onLine
                                           ├── toStop
                                           └── duration
                                                  │
                                       ┌──────────┴──────────┐
                                       ▼                     ▼
                               Vehicle₁ nextStop      Vehicle₁ expectedArrivalTime
                                   Stop_B                    10:07

    """

    out = set()

    for observation, vehicle in graph.subject_objects(EX.observedVehicle):
        for stop in graph.objects(observation, EX.atStop):
            for event_time in graph.objects(observation, EX.atTime):
                antecedents = {
                    (observation, EX.observedVehicle, vehicle),
                    (observation, EX.atStop, stop),
                    (observation, EX.atTime, event_time),
                }

                out.add((
                    (vehicle, EX.isActive, Literal(True)),
                    frozenset(antecedents),
                ))
                out.add(rule_transit_disability_supported(graph, observation, vehicle, stop, event_time))
                for line in graph.objects(vehicle, EX.assignedLine):
                    for connection in graph.objects(stop,EX.hasNextStopConnection):
                        if (connection, EX.onLine, line) not in graph:
                            continue
                        for next_stop in graph.objects(connection, EX.toStop):
                            for duration in graph.objects(connection, EX.duration):
                                expected_arrival = (event_time.toPython() + timedelta(minutes=float(duration)))
                                antecedents = {
                                    (observation, EX.observedVehicle, vehicle),
                                    (observation, EX.atStop, stop),
                                    (observation,EX.atTime,event_time),
                                    (vehicle, EX.assignedLine, line),
                                    (stop, EX.hasNextStopConnection, connection),
                                    (connection, EX.onLine, line),
                                    (connection, EX.toStop, next_stop),
                                    (connection, EX.duration, duration),
                                }
                                out.add((
                                    (vehicle, EX.nextStop, next_stop),
                                    frozenset(antecedents)
                                ))
                                out.add((
                                    (vehicle, EX.expectedArrivalTime, Literal(expected_arrival,datatype=XSD.dateTime)),
                                    frozenset(antecedents)
                                ))

    return out

def rule_transit_disability_supported(graph: Graph, observation, vehicle, stop, event_time):
    """
    Infer that a vehicle is disability supported if it is currently
    observed and is not marked as old.
    """

    # out = set()
    if (vehicle, EX.isOld, None) not in graph:
        antecedents = {
            (observation, EX.observedVehicle, vehicle),
            (observation, EX.atStop, stop),
            (observation, EX.atTime, event_time),
        }
        return (
            (vehicle, EX.isDisabilitySupported, Literal(True)),
            frozenset(antecedents),
        )
    return None

    # return out

# def rule_transit_live_jam(graph: Graph):
#     """Expose an active jam at a stop, retaining its event time as the object."""
#     out = set()
#     for observation, stop in graph.subject_objects(EX.jamAtStop):
#         for event_time in graph.objects(observation, EX.atTime):
#             antecedents = {
#                 (observation, EX.jamAtStop, stop),
#                 (observation, EX.atTime, event_time),
#             }
#             out.add(((stop, EX.hasLiveJamAt, event_time), frozenset(antecedents)))
#     return out
#
#
# def rule_transit_affected_by_jam(graph: Graph):
#     """Link a vehicle observation to a jam observation at the same stop/time."""
#     out = set()
#     # Index jams first so each vehicle reading is matched only with jams at the
#     # identical stop and event time.
#     jams_by_stop_time = defaultdict(list)
#     for jam, stop in graph.subject_objects(EX.jamAtStop):
#         for event_time in graph.objects(jam, EX.atTime):
#             jams_by_stop_time[(stop, event_time)].append(jam)
#
#     for observation, vehicle in graph.subject_objects(EX.observedVehicle):
#         for stop in graph.objects(observation, EX.atStop):
#             for event_time in graph.objects(observation, EX.atTime):
#                 for jam in jams_by_stop_time[(stop, event_time)]:
#                     antecedents = {
#                         (observation, EX.observedVehicle, vehicle),
#                         (observation, EX.atStop, stop),
#                         (observation, EX.atTime, event_time),
#                         (jam, EX.jamAtStop, stop),
#                         (jam, EX.atTime, event_time),
#                     }
#                     out.add(((observation, EX.affectedByJamObservation, jam),
#                              frozenset(antecedents)))
#     return out

def rule_transit_affected_by_jam(graph: Graph):
    """
    A vehicle observed at a stop within the active stream window is
    considered affected when that stop has an active jam observation.

                 ACTIVE JAM OBSERVATION
                           │
                           ▼
                  Jam occurs at Stop A
                           │
                           │
                           ▼
                 Affected Stop Rule
                           │
                           ▼
           Stop A affectedByJamObservation True
                     [Justification J₁]
                           │
            ┌──────────────┴──────────────┐
            │                             │
            ▼                             ▼
     Observation₁ atStop Stop A    Observation₁ observedVehicle
            │                             │
            └──────────────┬──────────────┘
                           │
                           │
                           ▼
                 Affected Vehicle Rule
                           │
                           ▼
           Vehicle₁ affectedByJamObservation True
                     [Justification J₁]
                           │
                           │
                 Vehicle₁ nextStop Stop B
                           │
                           ▼
                 Affected Next Stop Rule
                           │
                           ▼
           Stop B affectedByJamObservation True
                     [Justification J₂]


    """

    out = set()
    # ---------------------------------------------------------
    # 1. Jam observations make their stops affected
    # ---------------------------------------------------------

    affected_stops = set()
    for observation, stop in graph.subject_objects(EX.jamAtStop):

        antecedents = {(observation, EX.jamAtStop, stop)}
        out.add(((stop, EX.affectedByJamObservation, Literal(True)), frozenset(antecedents)))
        affected_stops.add(stop)

    # ---------------------------------------------------------
    # 2. Vehicles observed at affected stops become affected
    # ---------------------------------------------------------

    for observation, vehicle in graph.subject_objects(EX.observedVehicle):
        for stop in graph.objects(observation, EX.atStop):

            if stop not in affected_stops:
                continue

            vehicle_antecedents = {
                (observation, EX.observedVehicle, vehicle),
                (observation, EX.atStop, stop),
                (stop, EX.affectedByJamObservation, Literal(True)),
            }
            out.add(((vehicle, EX.affectedByJamObservation, Literal(True)), frozenset(vehicle_antecedents)))

            # -------------------------------------------------
            # 3. Vehicle's next stop becomes affected
            # -------------------------------------------------

            for next_stop in graph.objects(vehicle, EX.nextStop):
                next_stop_antecedents = vehicle_antecedents | {
                    (vehicle, EX.nextStop, next_stop)
                }
                out.add(((next_stop, EX.affectedByJamObservation, Literal(True)),  frozenset(next_stop_antecedents) ))

    return out

STREAM_RULES = [
    # These rules are evaluated alongside the reusable JTMS core rules.
    # ("transit-vehicle-stop", rule_transit_vehicle_stop),
    # ("transit-live-jam", rule_transit_live_jam),
    ("transit-affected-by-jam", rule_transit_affected_by_jam),
    ("transit-active-vehicle", rule_transit_active_vehicle),
    # ("transit-disability-supported", rule_transit_disability_supported),
]
STATIC_RULES = [
    ("materialise-stop-connections-from-segments", materialise_stop_connections),
]
