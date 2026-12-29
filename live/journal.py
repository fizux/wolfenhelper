"""What changed between two decoded castles, as short lines for the server's log.

Countdowns (a pursuer's delay, a chest's lock) are left out so the log stays readable."""
from castlemap import keys_str

ENDINGS = {0x40: 'caught', 0x50: 'shot dead', 0x60: 'blown up', 0xFF: 'escaped'}
YESNO = {True: 'yes', False: 'no'}


def _queue(pursuers):
    return ', '.join('%d behind (%d bullets, %d grenades)' % (q['behind'], q['bullets'], q['grenades'])
                     for q in pursuers) or 'none'


def _man(o):
    flags = ''.join(', ' + name for name, on in (('alerted', o['alerted'] and o['kind'] != 'body'),
                                                 ('hands up', o['held_up'] and o['kind'] != 'body')) if on)
    return '%s at row %d col %d (%d bullets, %d grenades%s)' % (
        o['kind'], o['row'], o['col'], o['bullets'], o['grenades'], flags)


def _chest(o):
    if not o['item']:
        return 'empty'
    return o['item'] + (' x%d' % o['quantity'] if o['item'] in ('bullets', 'grenades') else '')


def _describe(o):
    if o is None:
        return 'nothing'
    if o['kind'] in ('guard', 'ss', 'body'):
        return _man(o)
    if o['kind'] == 'chest':
        return 'chest (%s%s)' % (_chest(o), ', locked' if o['lock'] else '')
    if o['kind'] == 'door':
        return 'door (%s)' % ('shut' if o['shut'] else 'open')
    return o['kind']


def _objects(before, after):
    lines = []
    old = {o['slot']: o for o in before}
    new = {o['slot']: o for o in after}
    for slot in sorted(set(old) | set(new)):
        a, b = old.get(slot), new.get(slot)
        if a == b:
            continue
        head = 'slot %d: ' % slot
        if a is None or b is None or a['kind'] != b['kind']:
            lines.append(head + '%s -> %s' % (a['kind'] if a and b else _describe(a), _describe(b)))
        elif b['kind'] == 'chest':
            if a['lock'] and not b['lock']:
                lines.append(head + 'chest unlocked (%s)' % _chest(b))
            elif _chest(a) != _chest(b):
                lines.append(head + 'chest %s -> %s' % (_chest(a), _chest(b)))
        elif b['kind'] == 'door':
            if a['shut'] != b['shut']:
                lines.append(head + 'door %s' % ('shut' if b['shut'] else 'opened'))
        elif b['kind'] in ('guard', 'ss', 'body'):
            keys = ('bullets', 'grenades', 'alerted', 'held_up', 'vest', 'keys')
            if any(a[k] != b[k] for k in keys):
                lines.append(head + '%s -> %s' % (_man(a), _man(b)))
    return lines


def changes(before, after):
    """Lines describing how `after` differs from `before` (both from Castle.to_dict())."""
    p = after.get('player')
    if not p:
        return []
    o = before.get('player')
    if not o:
        return ['start: room %d, %d bullets, %d grenades, vest %s, uniform %s, keys %s, rank %s, '
                'pursuing SS: %s' % (p['room'], p['bullets'], p['grenades'], YESNO[p['vest']],
                                     YESNO[p['uniform']], keys_str(p['keys']), p['rank'],
                                     _queue(after['pursuers']))]
    lines = []
    if o['room'] != p['room']:
        lines.append('room %d -> %d (room change %d)' % (o['room'], p['room'], p['room_changes']))
    for name in ('bullets', 'grenades'):
        if o[name] != p[name]:
            lines.append('%s %d -> %d' % (name, o[name], p[name]))
    for name in ('uniform', 'vest', 'plans'):
        if o[name] != p[name]:
            lines.append('%s %s -> %s' % (name, YESNO[o[name]], YESNO[p[name]]))
    if o['keys'] != p['keys']:
        lines.append('keys %s -> %s' % (keys_str(o['keys']), keys_str(p['keys'])))
    if o['rank'] != p['rank']:
        lines.append('rank %s -> %s' % (o['rank'], p['rank']))
    if o['state'] != p['state']:
        lines.append('game state 0x%02X -> 0x%02X (%s)' % (o['state'], p['state'],
                                                           ENDINGS.get(p['state'], 'playing')))
    was, now = _queue(before['pursuers']), _queue(after['pursuers'])
    if was != now:
        lines.append('pursuing SS: %s -> %s' % (was, now))
    if before['will_follow'] != after['will_follow']:
        lines.append('SS here who will follow: %d -> %d' % (before['will_follow'], after['will_follow']))
    if o['room'] == p['room']:
        room = str(p['room'])
        if room in after['rooms'] and room in before['rooms']:
            lines += _objects(before['rooms'][room]['objects'], after['rooms'][room]['objects'])
    return lines
