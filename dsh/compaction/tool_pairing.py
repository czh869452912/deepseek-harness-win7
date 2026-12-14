"""Incremental tool-pairing cuts for one generation of a session surface."""
from weakref import WeakKeyDictionary


class _Balance:
    def __init__(self, generation):
        self.generation = generation
        self.cuts = [True]
        self.positions = {}
        self.open_calls = 0

    def extend(self, session, nodes):
        # Publish the tail only after every event validates. A retry following
        # corruption must see the last fully accepted prefix.
        start = len(self.cuts) - 1
        tail = nodes[start:]
        pending = []
        count = self.open_calls
        for seq in tail:
            event = session.eventAt(seq)
            if not isinstance(event, dict) or event.get('seq') != seq:
                raise ValueError('tool-pairing balance: surface seq %s has no matching session event (corrupt surface)' % seq)
            if event['type'] == 'assistant/message':
                count += sum(block['type'] == 'tool-call' for block in event['data']['message']['content'])
            elif event['type'] == 'tool/result':
                count -= 1
                if count < 0:
                    raise ValueError('tool-pairing balance: tool/result at surface seq %s has no matching tool-call (corrupt surface)' % seq)
            pending.append(count == 0)
        self.positions.update((seq, index) for index, seq in enumerate(tail, start))
        self.cuts.extend(pending)
        self.open_calls = count


_balances = WeakKeyDictionary()


def _cut(session, seq, offset):
    surface = session.surface
    nodes = surface.nodes
    generation = getattr(surface, 'replaceGeneration', None)
    if generation is None:
        generation = getattr(surface, 'replace_generation', None)
    try:
        cache = _balances.get(session) if generation is not None else None
    except TypeError:
        # Lightweight session views may not support weak references.
        generation = cache = None
    if cache is None or cache.generation != generation or len(cache.cuts) > len(nodes) + 1:
        cache = _Balance(generation)
        cache.extend(session, nodes)
        if generation is not None:
            _balances[session] = cache
    elif len(cache.cuts) <= len(nodes):
        cache.extend(session, nodes)
    index = cache.positions.get(seq) if type(seq) in (int, float) else None
    if index is None:
        raise ValueError('tool-pairing balance: surface seq %s not found' % seq)
    return cache.cuts[index + offset]


def tool_pairing_balanced_before(session, seq):
    return _cut(session, seq, 0)


def tool_pairing_balanced_after(session, seq):
    return _cut(session, seq, 1)


toolPairingBalancedBefore = tool_pairing_balanced_before
toolPairingBalancedAfter = tool_pairing_balanced_after
