#!/usr/bin/env python3
"""MasterProps stage 1/2 — build tickets + HTML, defer coupon codes.
Runs generate_live.main() but stubs the SaveCoupon network so the run finishes
well within the Cowork 45s shell budget. Coupon codes are filled in afterwards
by mp_publish_coupons.py. Writes index.html, template.html, tickets_data.json.
"""
import json, sys, time
import generate_live as g

class _Resp:
    @staticmethod
    def json():
        return {'Success': False, 'Value': '', 'Error': 'deferred-to-mp_publish_coupons'}

# Defer coupon generation (filled by stage 2) and drop courtesy sleeps
g.requests.post = lambda *a, **k: _Resp()
time.sleep = lambda *a, **k: None

# Los ids de billete (WKD-W1, SAT-S2...) se repiten todos los dias: un cupon viejo
# guardado en coupons.json apuntaria a OTRO billete. Se arranca siempre de cero.
(g.Path(__file__).parent / 'coupons.json').write_text('{}', encoding='utf-8')

# Solo se publica lo que despues se puede verificar (26-nov-2026): futbol, y solo
# partidos que el scoreboard publico de ESPN ya tiene cargados a esa hora. Asi cada
# seleccion publicada termina con resultado y el historial no queda con huecos.
import os
from datetime import datetime, timedelta, timezone
import mp_diario
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scripts'))
import escudos

_fetch = g.fetch_events
_crudos = []          # todos los partidos de futbol del feed, con el motivo si quedaron afuera
import mp_gambeta
# El modo Gambeta mira 4 dias (los picks de Gambeta salen con varios dias de anticipacion y con
# solo hoy y manana no alcanzan las selecciones para un billete de cuota x1000).
VENTANA_H = mp_gambeta.REGLAS['ventana_h'] if mp_gambeta.encendido() else 54
_eventos = {}         # sportEventId -> evento crudo del feed (lo usa el modo Gambeta)
_por_link = {}        # link del evento -> (local, visitante, liga, logo1, logo2)
_por_logo = {}        # logo de la casa -> (nombre del equipo en el feed, liga)

def _fetch_verificable(token):
    data = _fetch(token)
    items = data['items'] if isinstance(data, dict) else data
    now = datetime.now(timezone.utc)
    keep, ids = [], set()
    horas = VENTANA_H
    for e in items:
        ts = e.get('startDate') or 0
        if e.get('sportId') != 1 or not ts:
            continue
        ko = datetime.fromtimestamp(ts, tz=timezone.utc)
        t1, t2 = e.get('opponent1NameLocalization', ''), e.get('opponent2NameLocalization', '')
        crudo = {'t1': t1, 't2': t2, 'ts': ts, 'liga': e.get('tournamentNameLocalization', ''), 'motivo': 'ok'}
        _crudos.append(crudo)
        if ko < now or ko > now + timedelta(hours=horas):
            crudo['motivo'] = 'fuera de la ventana de %d h' % horas
            continue
        if not g.is_tournament_allowed(e.get('tournamentNameLocalization', ''), t1, t2):
            crudo['motivo'] = 'liga fuera de la lista permitida'
            continue
        eid = mp_diario.buscar_par(t1, t2, ko)
        if not eid:
            crudo['motivo'] = 'ESPN no tiene ese partido (no se podria cerrar)'
        if eid:
            keep.append(e)
            _eventos[e.get('sportEventId')] = e
            ids.add(eid)
            liga = e.get('tournamentNameLocalization', '')
            _por_link[e.get('link', '')] = (t1, t2, liga, (e.get('imageOpponent1') or [''])[0], (e.get('imageOpponent2') or [''])[0])
            for nombre, img in ((t1, e.get('imageOpponent1') or []), (t2, e.get('imageOpponent2') or [])):
                if img:
                    _por_logo[g.LOGO_BASE + img[0]] = (nombre, liga)
    print('ESPN: %d partidos verificables de %d eventos del feed' % (len(keep), len(items)))
    if _crudos:
        lejos = max(c['ts'] for c in _crudos)
        print('ESPN: el feed trae %d partidos de futbol, hasta %.0f h adelante; ventana usada %d h'
              % (len(_crudos), (lejos - now.timestamp()) / 3600.0, horas))
    json.dump(sorted(ids), open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.espn_ok.json'), 'w'))
    if isinstance(data, dict):
        data['items'] = keep
        return data
    return keep

g.fetch_events = _fetch_verificable

# ...y solo selecciones que el resolver sabe cerrar con marcador, entretiempo y orden
# de los goles (afuera "Penal", y los mercados con texto ambiguo).
_pool = g.build_prop_pool

def _pool_resoluble(*a, **k):
    props = _pool(*a, **k)
    if os.environ.get('MP_DUMP') == '1':
        import collections, re as _re
        c = collections.Counter()
        for p in props:
            t = p.get('prop', '')
            mk = p.get('match_key', '')
            for n in sorted([g.short_name(x) for x in mk.split(' vs ')], key=len, reverse=True):
                if n:
                    t = t.replace(n, 'EQ')
            c[(p.get('type_id'), _re.sub(r'-?\d+(\.\d+)?', 'N', t), 'gen' if not p.get('logo') and ' vs ' in p.get('player', '') and not p.get('player', '').startswith('(') else 'eq')] += 1
        for (ty, t, cl), n in sorted(c.items(), key=lambda x: -x[1])[:70]:
            print('DUMP %5d  tipo %-5s %-3s %s' % (n, ty, cl, t))
    ok = [p for p in props if mp_diario.resoluble(p.get('player', ''), p.get('prop', ''))]
    # Fuera las combinadas "X Gana y Mas de N goles" / "X No pierde y ..." (4-dic-2026). En 214
    # publicadas del 26-nov al 3-dic acertaron 22 % a cuota media 1,57: el texto no describe lo
    # que la casa paga (la version "- No" del mercado se reescribia como "Gana y Menos de",
    # que es otra apuesta). No vuelven hasta tener el texto verificado contra el cupon.
    antes = len(ok)
    ok = [p for p in ok if not mp_diario.es_combinada(p.get('prop', ''))]
    print('     combinadas afuera: %d' % (antes - len(ok)))
    # Escudos de gambeta.ai (curados y optimizados) en lugar del logo de la casa, cuando el
    # equipo se reconoce con certeza; si no, queda el de la casa (27-nov-2026, Mauro).
    n = 0
    for p in ok:
        if not p.get('logo'):
            # Seleccion "de partido" (Mas de 2.5 goles en A vs B): los dos escudos
            ev = _por_link.get(p.get('link', ''))
            if ev:
                t1, t2, liga, i1, i2 = ev
                a = escudos.escudo(t1, liga) or (g.LOGO_BASE + i1 if i1 else '')
                b = escudos.escudo(t2, liga) or (g.LOGO_BASE + i2 if i2 else '')
                if a and b:
                    p['logoA'], p['logoB'] = a, b
            continue
        crudo, liga = _por_logo.get(p['logo'], ('', p.get('match', '')))
        eq = mp_diario.equipos(p.get('player', ''))
        u = escudos.escudo([crudo, eq[1] if eq and eq[0] == 'paren' else ''], liga)
        if u:
            p['logo'] = u
            n += 1
    print('     escudos de gambeta: %d de %d con logo' % (n, sum(1 for p in ok if p.get('logo'))))
    print('     resolubles: %d de %d' % (len(ok), len(props)))
    return ok

g.build_prop_pool = _pool_resoluble

# Modo estricto (MP_ESTRICTO=1): solo selecciones con ventaja medida contra Pinnacle.
import mp_estricto
if mp_estricto.encendido():
    if getattr(g, 'HAS_INTEL', False):
        mp_estricto.solo_pinnacle(g.MarketIntel)
    g.build_tickets = mp_estricto.build_tickets
    print('MODO ESTRICTO encendido')

# Modo Gambeta (MP_GAMBETA=1): billetes largos armados con los picks de gambeta.ai.
def _escudos_de(link):
    """(escudo del local, escudo del visitante) de un partido del feed: gambeta.ai o, si no, el de la casa."""
    ev = _por_link.get(link or '')
    if not ev:
        return '', ''
    t1, t2, liga, i1, i2 = ev
    return (escudos.escudo(t1, liga) or (g.LOGO_BASE + i1 if i1 else ''),
            escudos.escudo(t2, liga) or (g.LOGO_BASE + i2 if i2 else ''))


if mp_gambeta.encendido():
    mp_gambeta.instalar(g, _eventos, mp_diario.parecido, mp_diario.resoluble, _crudos, _escudos_de)
    # La tanda larga (megalodones y whales) abarca toda la ventana, no solo hoy y manana.
    _bpp = g.build_prop_pool

    def _pool_largo(data, start_ts_min=None, start_ts_max=None, day_label=None):
        if day_label == 'weekend' and start_ts_min is not None:
            start_ts_max = max(start_ts_max or 0, time.time() + VENTANA_H * 3600)
        return _bpp(data, start_ts_min=start_ts_min, start_ts_max=start_ts_max, day_label=day_label)

    _pool_largo._intel = getattr(_bpp, '_intel', None)
    g.build_prop_pool = _pool_largo
    print('MODO GAMBETA encendido')

t0 = time.time()
g.main()
print('mp_build OK in %.1fs' % (time.time() - t0))
