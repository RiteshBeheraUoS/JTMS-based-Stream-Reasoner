from rdflib import RDF, RDFS, OWL, URIRef, BNode
from collections import defaultdict
from rdflib.collection import Collection

# ======================================================== rule functions
# Each function takes an rdflib.Graph of currently-believed (IN) triples
# and returns a set of (consequent_triple, antecedents_frozenset) pairs.
# Rule names mirror the W3C RDF/RDFS/OWL2-RL spec

def rule_rdf1(graph):
    out = set()
    for s, p, o in graph:
        out.add(((p, RDF.type, RDF.Property), frozenset({(s, p, o)})))
    return out


def rule_rdfs2(graph):
    out = set()
    for p, c in graph.subject_objects(RDFS.domain):
        for x, y in graph.subject_objects(p):
            out.add(((x, RDF.type, c), frozenset({(p, RDFS.domain, c), (x, p, y)})))
    return out


def rule_rdfs3(graph):
    out = set()
    for p, c in graph.subject_objects(RDFS.range):
        for x, y in graph.subject_objects(p):
            if isinstance(y, (URIRef, BNode)):
                out.add(((y, RDF.type, c), frozenset({(p, RDFS.range, c), (x, p, y)})))
    return out


def rule_rdfs4a(graph):
    out = set()
    for s, p, o in graph:
        out.add(((s, RDF.type, RDFS.Resource), frozenset({(s, p, o)})))
    return out


def rule_rdfs4b(graph):
    out = set()
    for s, p, o in graph:
        if isinstance(o, (URIRef, BNode)):
            out.add(((o, RDF.type, RDFS.Resource), frozenset({(s, p, o)})))
    return out


def rule_rdfs5(graph):
    out = set()
    for p1, p2 in graph.subject_objects(RDFS.subPropertyOf):
        for p2b, p3 in graph.subject_objects(RDFS.subPropertyOf):
            if p2 == p2b:
                out.add(((p1, RDFS.subPropertyOf, p3),
                          frozenset({(p1, RDFS.subPropertyOf, p2), (p2, RDFS.subPropertyOf, p3)})))
    return out


def rule_rdfs6(graph):
    out = set()
    for p in graph.subjects(RDF.type, RDF.Property):
        out.add(((p, RDFS.subPropertyOf, p), frozenset({(p, RDF.type, RDF.Property)})))
    return out


def rule_rdfs7(graph):
    out = set()
    for p1, p2 in graph.subject_objects(RDFS.subPropertyOf):
        for x, y in graph.subject_objects(p1):
            out.add(((x, p2, y), frozenset({(p1, RDFS.subPropertyOf, p2), (x, p1, y)})))
    return out


def rule_rdfs8(graph):
    out = set()
    for c in graph.subjects(RDF.type, RDFS.Class):
        out.add(((c, RDFS.subClassOf, RDFS.Resource), frozenset({(c, RDF.type, RDFS.Class)})))
    return out


def rule_rdfs9(graph):
    out = set()
    for x, c1 in graph.subject_objects(RDF.type):
        for c2 in graph.objects(c1, RDFS.subClassOf):
            out.add(((x, RDF.type, c2), frozenset({(x, RDF.type, c1), (c1, RDFS.subClassOf, c2)})))
    return out


def rule_rdfs10(graph):
    out = set()
    for c in graph.subjects(RDF.type, RDFS.Class):
        out.add(((c, RDFS.subClassOf, c), frozenset({(c, RDF.type, RDFS.Class)})))
    return out


def rule_rdfs11(graph):
    out = set()
    for c1, c2 in graph.subject_objects(RDFS.subClassOf):
        for c2b, c3 in graph.subject_objects(RDFS.subClassOf):
            if c2 == c2b:
                out.add(((c1, RDFS.subClassOf, c3),
                          frozenset({(c1, RDFS.subClassOf, c2), (c2, RDFS.subClassOf, c3)})))
    return out


def rule_rdfs12(graph):
    out = set()
    for p in graph.subjects(RDF.type, RDFS.ContainerMembershipProperty):
        out.add(((p, RDFS.subPropertyOf, RDFS.member),
                  frozenset({(p, RDF.type, RDFS.ContainerMembershipProperty)})))
    return out


def rule_rdfs13(graph):
    out = set()
    for x in graph.subjects(RDF.type, RDFS.Datatype):
        out.add(((x, RDFS.subClassOf, RDFS.Literal), frozenset({(x, RDF.type, RDFS.Datatype)})))
    return out


def rule_eq_sym(graph):
    out = set()
    for x, y in graph.subject_objects(OWL.sameAs):
        out.add(((y, OWL.sameAs, x), frozenset({(x, OWL.sameAs, y)})))
    return out


def rule_eq_trans(graph):
    out = set()
    for x, y in graph.subject_objects(OWL.sameAs):
        for y2, z in graph.subject_objects(OWL.sameAs):
            if y == y2 and x != z:
                out.add(((x, OWL.sameAs, z), frozenset({(x, OWL.sameAs, y), (y, OWL.sameAs, z)})))
    return out


def rule_eq_rep_s(graph):
    out = set()
    for s, s2 in graph.subject_objects(OWL.sameAs):
        for p, o in graph.predicate_objects(s):
            if p != OWL.sameAs:
                out.add(((s2, p, o), frozenset({(s, OWL.sameAs, s2), (s, p, o)})))
    return out


def rule_eq_rep_p(graph):
    out = set()
    for p, p2 in graph.subject_objects(OWL.sameAs):
        for s, o in graph.subject_objects(p):
            out.add(((s, p2, o), frozenset({(p, OWL.sameAs, p2), (s, p, o)})))
    return out


def rule_eq_rep_o(graph):
    out = set()
    for o, o2 in graph.subject_objects(OWL.sameAs):
        for s, p in graph.subject_predicates(o):
            if p != OWL.sameAs:
                out.add(((s, p, o2), frozenset({(o, OWL.sameAs, o2), (s, p, o)})))
    return out


def rule_prp_fp(graph):
    out = set()
    for p in graph.subjects(RDF.type, OWL.FunctionalProperty):
        by_subject = defaultdict(set)
        for x, y in graph.subject_objects(p):
            by_subject[x].add(y)
        for x, values in by_subject.items():
            values = list(values)
            for i in range(len(values)):
                for j in range(i + 1, len(values)):
                    if values[i] != values[j]:
                        out.add(((values[i], OWL.sameAs, values[j]),
                                  frozenset({(p, RDF.type, OWL.FunctionalProperty),
                                             (x, p, values[i]), (x, p, values[j])})))
    return out


def rule_prp_ifp(graph):
    out = set()
    for p in graph.subjects(RDF.type, OWL.InverseFunctionalProperty):
        by_object = defaultdict(set)
        for x, y in graph.subject_objects(p):
            by_object[y].add(x)
        for y, subs in by_object.items():
            subs = list(subs)
            for i in range(len(subs)):
                for j in range(i + 1, len(subs)):
                    if subs[i] != subs[j]:
                        out.add(((subs[i], OWL.sameAs, subs[j]),
                                  frozenset({(p, RDF.type, OWL.InverseFunctionalProperty),
                                             (subs[i], p, y), (subs[j], p, y)})))
    return out


def rule_prp_symp(graph):
    out = set()
    for p in graph.subjects(RDF.type, OWL.SymmetricProperty):
        for x, y in graph.subject_objects(p):
            out.add(((y, p, x), frozenset({(p, RDF.type, OWL.SymmetricProperty), (x, p, y)})))
    return out


def rule_prp_trp(graph):
    out = set()
    for p in graph.subjects(RDF.type, OWL.TransitiveProperty):
        edges = list(graph.subject_objects(p))
        for x, y in edges:
            for y2, z in edges:
                if y == y2:
                    out.add(((x, p, z), frozenset({(p, RDF.type, OWL.TransitiveProperty),
                                                     (x, p, y), (y, p, z)})))
    return out


def rule_prp_eqp(graph):
    out = set()
    for p, q in graph.subject_objects(OWL.equivalentProperty):
        for x, y in graph.subject_objects(p):
            out.add(((x, q, y), frozenset({(p, OWL.equivalentProperty, q), (x, p, y)})))
        for x, y in graph.subject_objects(q):
            out.add(((x, p, y), frozenset({(p, OWL.equivalentProperty, q), (x, q, y)})))
    return out


def rule_prp_inv(graph):
    out = set()
    for p, q in graph.subject_objects(OWL.inverseOf):
        for x, y in graph.subject_objects(p):
            out.add(((y, q, x), frozenset({(p, OWL.inverseOf, q), (x, p, y)})))
        for x, y in graph.subject_objects(q):
            out.add(((y, p, x), frozenset({(p, OWL.inverseOf, q), (x, q, y)})))
    return out


def rule_cax_eqc(graph):
    out = set()
    for c, d in graph.subject_objects(OWL.equivalentClass):
        for x in graph.subjects(RDF.type, c):
            out.add(((x, RDF.type, d), frozenset({(c, OWL.equivalentClass, d), (x, RDF.type, c)})))
        for x in graph.subjects(RDF.type, d):
            out.add(((x, RDF.type, c), frozenset({(c, OWL.equivalentClass, d), (x, RDF.type, d)})))
    return out


def _rdf_list_items(graph, list_node):
    if list_node is None or list_node == RDF.nil:
        return []
    try:
        return list(Collection(graph, list_node))
    except Exception:
        return []


def rule_cls_int(graph):
    out = set()
    for c, list_node in graph.subject_objects(OWL.intersectionOf):
        members = _rdf_list_items(graph, list_node)
        if not members:
            continue
        decl = (c, OWL.intersectionOf, list_node)
        for x in graph.subjects(RDF.type, c):
            for m in members:
                out.add(((x, RDF.type, m), frozenset({decl, (x, RDF.type, c)})))
        member_sets = [set(graph.subjects(RDF.type, m)) for m in members]
        if member_sets:
            common = set.intersection(*member_sets)
            for x in common:
                antecedents = {decl} | {(x, RDF.type, m) for m in members}
                out.add(((x, RDF.type, c), frozenset(antecedents)))
    return out


def rule_cls_uni(graph):
    out = set()
    for c, list_node in graph.subject_objects(OWL.unionOf):
        members = _rdf_list_items(graph, list_node)
        decl = (c, OWL.unionOf, list_node)
        for m in members:
            for x in graph.subjects(RDF.type, m):
                out.add(((x, RDF.type, c), frozenset({decl, (x, RDF.type, m)})))
    return out


def rule_cls_svf(graph):
    out = set()
    for r, c in graph.subject_objects(OWL.someValuesFrom):
        for p in graph.objects(r, OWL.onProperty):
            for x, y in graph.subject_objects(p):
                if (y, RDF.type, c) in graph:
                    out.add(((x, RDF.type, r),
                              frozenset({(r, OWL.someValuesFrom, c), (r, OWL.onProperty, p),
                                         (x, p, y), (y, RDF.type, c)})))
    return out


def rule_cls_avf(graph):
    out = set()
    for r, c in graph.subject_objects(OWL.allValuesFrom):
        for p in graph.objects(r, OWL.onProperty):
            for x in graph.subjects(RDF.type, r):
                for y in graph.objects(x, p):
                    out.add(((y, RDF.type, c),
                              frozenset({(r, OWL.allValuesFrom, c), (r, OWL.onProperty, p),
                                         (x, RDF.type, r), (x, p, y)})))
    return out


def rule_cls_hv(graph):
    out = set()
    for r, v in graph.subject_objects(OWL.hasValue):
        for p in graph.objects(r, OWL.onProperty):
            for x in graph.subjects(RDF.type, r):
                out.add(((x, p, v), frozenset({(r, OWL.hasValue, v), (r, OWL.onProperty, p),
                                                 (x, RDF.type, r)})))
            for x in graph.subjects(p, v):
                out.add(((x, RDF.type, r), frozenset({(r, OWL.hasValue, v), (r, OWL.onProperty, p),
                                                         (x, p, v)})))
    return out


CORE_RULES = [
    ("rdf1", rule_rdf1),
    ("rdfs2", rule_rdfs2), ("rdfs3", rule_rdfs3), ("rdfs5", rule_rdfs5),
    ("rdfs7", rule_rdfs7), ("rdfs9", rule_rdfs9), ("rdfs11", rule_rdfs11),
    ("rdfs12", rule_rdfs12), ("rdfs13", rule_rdfs13),
    ("Same-as Symmetry", rule_eq_sym), ("Same-as Transitivity", rule_eq_trans),
    ("Same-as Subject Replacement", rule_eq_rep_s), ("Same-as Predicate Replacement", rule_eq_rep_p), ("Same-as Object Replacement", rule_eq_rep_o),
    ("Functional Property", rule_prp_fp), ("Inverse Functional Property", rule_prp_ifp), ("Symmetric Property", rule_prp_symp),
    ("Transitive Property", rule_prp_trp), ("Equivalent Property", rule_prp_eqp), ("Inverse Property", rule_prp_inv),
    ("Equivalent Class", rule_cax_eqc), ("Intersection Class", rule_cls_int), ("Union Class", rule_cls_uni),
    ("Some Values From Restriction", rule_cls_svf), ("All Values From Restriction", rule_cls_avf), ("Has Value Restriction", rule_cls_hv),
]

AXIOMATIC_RULES = [
    ("rdfs4a", rule_rdfs4a), ("rdfs4b", rule_rdfs4b),
    ("rdfs6", rule_rdfs6), ("rdfs8", rule_rdfs8), ("rdfs10", rule_rdfs10),
]
