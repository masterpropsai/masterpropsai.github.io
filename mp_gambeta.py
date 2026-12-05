#!/usr/bin/env python3
"""Modo GAMBETA (4-dic-2026, pedido de Mauro): los billetes largos se arman con los
pronosticos de gambeta.ai en lugar de las selecciones sueltas del feed.

Por que: medido del 26-nov al 3-dic, el armado propio no le gana a la casa. Mauro pidio usar
"todo lo de Gambeta": sus picks publicados MAS los de confianza Media que su piso no publica,
y seguir armando billetes de cuota total altisima.

Como:
  * picks publicados y pendientes: https://gambeta.ai/api/sb?type=historial
  * candidatos de confianza Media: /mp-candidatos del worker de Gambeta
  * cada pick se cruza con el partido del feed de DBbet (los DOS nombres parecidos y la hora
    a menos de 3 h) y con el mercado de la casa; la cuota es la de DBbet, no la de Gambeta;
  * cada seleccion paga entre 1,40 y 3,30 (entran los empates), una por partido;
  * los billetes se arman combinando esas selecciones: cuanto mas largas, mas cuota total.
Lo que no se puede cruzar con certeza NO entra.

Se enciende con MP_GAMBETA=1 (mp_build.py lo engancha). Apagado, no cambia nada.
"""
import json
import math
import os
import random
import re
import urllib.request

HISTORIAL = 'https://gambeta.ai/api/sb?type=historial'
CANDIDATOS = 'https://apuestas-api.mauro-union10.workers.dev/mp-candidatos'

REGLAS = {
    'cuota_min': 1.40,
    'cuota_max': 3.30,
    'ventana_h': 100,           # los billetes largos miran 4 dias
    'horas': 3,                 # diferencia maxima de horario entre Gambeta y el feed
    'max_patas': 15,
    'intentos': 4000,
    'tope': {'megalodon': 6, 'whale': 8, 'shark': 8, 'hunter': 4},
    'parecido_max': 0.75,       # dos billetes del mismo tier no comparten mas del 75 % de las patas
}

# Tipos de mercado del feed de DBbet (familia 1xBet)
T_LOCAL, T_EMPATE, T_VISITA, T_1X, T_12, T_X2, T_HCP1, T_HCP2, T_MAS, T_MENOS, T_AMBOS_SI = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 180


# Mismo club, nombre distinto entre Gambeta (The Odds API) y el feed de DBbet. Solo pares
# comprobados a mano en una corrida real; no agregar por parecido.
ALIAS = {
    'rennes': 'Stade Rennais',
    'basaksehir': 'Istanbul BFK',
    'nec nijmegen': 'N.E.C.',
    'erzurum bb': 'BB Erzurumspor',
}


def _nombres(n):
    a = ALIAS.get((n or '').strip().lower())
    return [n, a] if a else [n]


def _par(parecido, nombre, del_feed):
    return max(parecido(x, del_feed) for x in _nombres(nombre))


def encendido():
    return os.environ.get('MP_GAMBETA', '') == '1'


def _get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'masterprops-bot'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))


def _ts(iso):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(iso).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return 0


def traer(ahora):
    """Picks de Gambeta de futbol que todavia no empezaron: publicados + confianza Media."""
    picks = []
    try:
        hist = _get(HISTORIAL)[0]['historial_full']
        for x in hist:
            if x.get('result') != 'pending' or x.get('sport') != 'futbol':
                continue
            ts = _ts(x.get('date'))
            if ts > ahora:
                picks.append({'home': x.get('homeRaw') or x.get('home') or '', 'away': x.get('awayRaw') or x.get('away') or '',
                              'home_corto': x.get('home') or '', 'away_corto': x.get('away') or '',
                              'ts': ts, 'rec': x.get('rec') or '', 'bvr': x.get('bvr') or 0, 'origen': 'publicado', 'side': x.get('_recSide'),
                              'cuota_gambeta': x.get('odds')})
    except Exception as e:
        print('   GAMBETA: no pude leer el historial (%s)' % e)
    n_pub = len(picks)
    try:
        for x in _get(CANDIDATOS).get('items') or []:
            ts = (x.get('ts') or 0) / 1000.0
            if ts > ahora:
                picks.append({'home': x.get('home') or '', 'away': x.get('away') or '', 'home_corto': '', 'away_corto': '',
                              'ts': ts, 'rec': x.get('rec') or '', 'bvr': x.get('bvr') or 0, 'origen': 'media', 'side': x.get('side'),
                              'cuota_gambeta': x.get('odds')})
    except Exception as e:
        print('   GAMBETA: no pude leer los candidatos de confianza Media (%s)' % e)
    print('   GAMBETA: %d picks publicados pendientes + %d de confianza Media' % (n_pub, len(picks) - n_pub))
    return picks


def leer_rec(p):
    """Seleccion de Gambeta -> (mercado, lado, linea) o None si no es un mercado que se cruza.
    lado: 'home' | 'away' ; linea: numero."""
    rec = (p.get('rec') or '').strip()
    low = rec.lower()

    def lado_de(nombre):
        n = nombre.strip().lower()
        if n in ('local',):
            return 'home'
        if n in ('visitante',):
            return 'away'
        hallados = set()
        for lado in ('home', 'away'):
            for k in (lado, lado + '_corto'):
                v = (p.get(k) or '').strip().lower().rstrip('…').strip()
                # 'Osasuna' es 'CA Osasuna'; 'Akron Tolyatti' es 'FC Akron Tolyatti'
                if v and (n == v or n.startswith(v) or v.startswith(n) or (len(n) >= 5 and n in v) or (len(v) >= 5 and v in n)):
                    hallados.add(lado)
        if len(hallados) == 1:
            return hallados.pop()
        # Sin nombre claro (o los dos equipos lo contienen): vale el lado que anoto Gambeta.
        return p.get('side') if p.get('side') in ('home', 'away') and not hallados else None

    if low == 'empate':
        return 'empate', None, None
    if low in ('ambos marcan', 'ambos equipos marcan'):
        return 'ambos', None, None
    m = re.match(r'doble (1x|x2|12)$', low)
    if m:
        return 'doble', m.group(1), None
    m = re.match(r'(más|menos) de (\d+(?:\.\d+)?)(?: goles)?$', low)
    if m:
        return ('mas' if m.group(1) == 'más' else 'menos'), None, float(m.group(2))
    m = re.match(r'gana (.+?) \(empate no válido\)$', rec, re.I)
    if m:
        lado = lado_de(m.group(1))
        return ('hcp', lado, 0.0) if lado else None
    m = re.match(r'hándicap (.+?) ([+-]?\d+(?:\.\d+)?)$', rec, re.I)
    if m:
        lado = lado_de(m.group(1))
        return ('hcp', lado, float(m.group(2))) if lado else None
    m = re.match(r'gana (.+)$', rec, re.I)
    if m and '(' not in rec and ' a ' not in low:
        lado = lado_de(m.group(1))
        return ('gana', lado, None) if lado else None
    return None


def _cuota(evento, tipo, param=None):
    for o in evento.get('oddsLocalization') or []:
        if o.get('isBlocked') or o.get('type') != tipo:
            continue
        if param is not None and abs(float(o.get('parameter') or 0) - param) > 1e-6:
            continue
        v = o.get('oddsMarket') or 0
        if v and v > 1:
            return o, round(float(v), 2)
    return None, None


def cruzar(picks, pool, eventos, g, parecido, resoluble=None, crudos=None, escudos_de=None):
    """Cada pick de Gambeta -> seleccion lista para el billete (con la cuota de DBbet)."""
    por_juego = {}
    for p in pool:
        por_juego.setdefault(p.get('game_id'), p)       # una seleccion cualquiera del partido: molde
    motivos, sel, sin_cruce = {}, {}, []
    import time as _t
    ahora = _t.time()

    def fuera(m):
        motivos[m] = motivos.get(m, 0) + 1

    for pk in picks:
        mejor = None
        for gid, molde in por_juego.items():
            ev = eventos.get(gid)
            if not ev or abs((ev.get('startDate') or 0) - pk['ts']) > REGLAS['horas'] * 3600:
                continue
            t1, t2 = ev.get('opponent1NameLocalization', ''), ev.get('opponent2NameLocalization', '')
            for inv, (a, b) in ((False, (t1, t2)), (True, (t2, t1))):
                s1, s2 = _par(parecido, pk['home'], a), _par(parecido, pk['away'], b)
                if min(s1, s2) >= 0.6 and (mejor is None or s1 + s2 > mejor[0]):
                    mejor = (s1 + s2, gid, inv)
        if not mejor:
            # Por que no cruzo: se busca el partido en TODO el feed, tambien entre los descartados.
            motivo, cerca = 'no esta en el feed de DBbet', None
            for c in crudos or []:
                if abs(c['ts'] - pk['ts']) > REGLAS['horas'] * 3600:
                    continue
                for a, b in ((c['t1'], c['t2']), (c['t2'], c['t1'])):
                    s1, s2 = _par(parecido, pk['home'], a), _par(parecido, pk['away'], b)
                    if max(s1, s2) >= 0.6 and (cerca is None or s1 + s2 > cerca[0]):
                        cerca = (s1 + s2, c, min(s1, s2))
            if cerca:
                c = cerca[1]
                if cerca[2] < 0.6:
                    motivo = 'un nombre no coincide'
                elif c['motivo'] == 'ok':
                    motivo = 'el partido no esta en la tanda de ese dia'
                else:
                    motivo = c['motivo']
                sin_cruce.append('%s vs %s -> feed: %s vs %s [%s] | %s' % (pk['home'], pk['away'], c['t1'], c['t2'], c['liga'][:24], motivo))
            elif pk['ts'] - ahora > REGLAS['ventana_h'] * 3600:
                motivo = 'partido de mas adelante (fuera de la ventana)'
            else:
                sin_cruce.append('%s vs %s -> %s' % (pk['home'], pk['away'], motivo))
            fuera(motivo)
            continue
        _, gid, inv = mejor
        ev, molde = eventos[gid], por_juego[gid]
        leido = leer_rec(pk)
        if not leido:
            fuera('mercado que no se cruza (%s)' % re.sub(r'\d+(\.\d+)?', 'N', pk['rec'])[:28])
            continue
        mercado, lado, linea = leido
        if inv and lado in ('home', 'away'):
            lado = 'away' if lado == 'home' else 'home'
        if inv and mercado == 'doble' and lado in ('1x', 'x2'):
            lado = 'x2' if lado == '1x' else '1x'
        t1, t2 = ev.get('opponent1NameLocalization', ''), ev.get('opponent2NameLocalization', '')
        n1, n2 = g.short_name(t1), g.short_name(t2)
        gen = '%s vs %s' % (n1, n2)
        eq = lambda l: '(%s vs) %s' % ((g.abbrev(n2), n1) if l == 'home' else (g.abbrev(n1), n2))
        nom = lambda l: n1 if l == 'home' else n2
        o = cuota = None
        es_ganador, texto, jugador = False, '', gen
        if mercado == 'gana':
            o, cuota = _cuota(ev, T_LOCAL if lado == 'home' else T_VISITA)
            texto, jugador, es_ganador = 'Gana %s' % nom(lado), eq(lado), True
        elif mercado == 'empate':
            o, cuota = _cuota(ev, T_EMPATE)
            texto = 'Empate'
        elif mercado == 'doble':
            if lado == '12':
                o, cuota = _cuota(ev, T_12)
                texto = 'Gana cualquiera de los dos'
            else:
                l = 'home' if lado == '1x' else 'away'
                o, cuota = _cuota(ev, T_1X if lado == '1x' else T_X2)
                texto, jugador, lado, es_ganador = 'Gana %s o Empate' % nom(l), eq(l), l, True
        elif mercado in ('mas', 'menos'):
            o, cuota = _cuota(ev, T_MAS if mercado == 'mas' else T_MENOS, linea)
            texto = '%s de %g goles' % ('Más' if mercado == 'mas' else 'Menos', linea)
        elif mercado == 'ambos':
            o, cuota = _cuota(ev, T_AMBOS_SI)
            texto = 'Ambos anotan - Sí'
        elif mercado == 'hcp':
            # El signo del handicap se toma del texto que ya arma el generador desde el feed.
            esperado = 'HÁ %s %s' % (nom(lado), ('0' if linea == 0 else '%+g' % linea))
            for p in pool:
                if p.get('game_id') == gid and p.get('prop') == esperado:
                    o, cuota = {'type': p.get('type_id'), 'parameter': p.get('param'), 'playerId': p.get('player_id')}, p['odd']
                    break
            texto, jugador = esperado, eq(lado)
        if not cuota:
            fuera('la casa no ofrece ese mercado en ese partido')
            continue
        if resoluble and not resoluble(jugador, texto):
            fuera('seleccion que despues no se podria cerrar con el marcador')
            continue
        if not (REGLAS['cuota_min'] <= cuota <= REGLAS['cuota_max']):
            fuera('cuota fuera de 1,40 a 3,30')
            continue
        s = dict(molde)
        for k in ('logoA', 'logoB'):
            s.pop(k, None)
        # El molde es una seleccion cualquiera del partido: su escudo puede ser el del rival.
        ea, eb = escudos_de(molde.get('link')) if escudos_de else ('', '')
        if jugador == gen:
            s['logo'] = ''
            if ea and eb:
                s['logoA'], s['logoB'] = ea, eb
        else:
            s['logo'] = ea if lado == 'home' else eb
        s.update({
            'player': jugador, 'prop': texto, 'odd': cuota, 'team': '' if jugador == gen else g.abbrev(nom(lado)),
            'is_winner': es_ganador, 'side': lado if lado in ('home', 'away') else 'home',
            'edge': None, 'sharp_edge': None, 'model_p': None, 'edge_source': None,
            'type_id': o.get('type', 0), 'param': o.get('parameter', 0), 'player_id': o.get('playerId', 0),
            'gambeta': pk['origen'], 'bvr': pk['bvr'], 'kick': ev.get('startDate') or 0,
        })
        # Una seleccion por partido: manda la publicada y, a igualdad, la de mas confianza.
        peso = (1 if pk['origen'] == 'publicado' else 0, pk['bvr'])
        if gid not in sel or peso > sel[gid][0]:
            if gid in sel:
                fuera('segundo pick del mismo partido')
            sel[gid] = (peso, s)
        else:
            fuera('segundo pick del mismo partido')
    out = [v[1] for v in sel.values()]
    print('   GAMBETA: %d picks de Gambeta en la ventana -> %d selecciones cruzadas con DBbet' % (len(picks), len(out)))
    for m, n in sorted(motivos.items(), key=lambda x: -x[1]):
        print('   GAMBETA   afuera %d: %s' % (n, m))
    for x in sin_cruce[:30]:
        print('   GAMBETA   sin cruce: %s' % x)
    for s in sorted(out, key=lambda s: s['kick']):
        print('   GAMBETA   + %-34s | %-30s | cuota %.2f | %s bvr %s'
              % (s['player'][:34], s['prop'][:30], s['odd'], s['gambeta'], s['bvr']))
    return out


def tier_de(total):
    return 'megalodon' if total >= 1000 else 'whale' if total >= 100 else 'shark' if total >= 10 else 'hunter' if total >= 3 else None


def armar(sel, rnd=None):
    """Billetes largos con las selecciones de Gambeta. Sin repetir combinacion y sin que dos
    billetes del mismo tier sean casi iguales."""
    rnd = rnd or random.Random()
    n = len(sel)
    if n < 2:
        print('   GAMBETA: %d seleccion(es): no alcanza para un billete' % n)
        return []
    pesos = [3.0 if s['gambeta'] == 'publicado' else 1.5 for s in sel]
    vistos, por_tier = set(), {k: [] for k in REGLAS['tope']}
    tamanos = list(range(2, min(n, REGLAS['max_patas']) + 1))
    for _ in range(REGLAS['intentos']):
        k = rnd.choice(tamanos)
        idx = set()
        while len(idx) < k:
            idx.add(rnd.choices(range(n), weights=pesos)[0])
        clave = frozenset(idx)
        if clave in vistos:
            continue
        vistos.add(clave)
        legs = sorted((sel[i] for i in idx), key=lambda s: s['kick'])
        total = math.prod(l['odd'] for l in legs)
        t = tier_de(total)
        if not t:
            continue
        pub = sum(1 for l in legs if l['gambeta'] == 'publicado') / len(legs)
        por_tier[t].append({'tier': t, 'legs': legs, 'total_odds': round(total, 1), 'clave': clave, 'pub': pub,
                            'confidence': 5 if pub >= 0.6 else 4, 'model_score': None, 'avg_edge': None, 'model_coverage': 0.0})
    tickets = []
    for t, tope in REGLAS['tope'].items():
        elegidos = []
        # Primero los que llevan mas picks publicados; despues, mas cuota.
        for c in sorted(por_tier[t], key=lambda x: (-x['pub'], -x['total_odds'])):
            if len(elegidos) >= tope:
                break
            if any(len(c['clave'] & e['clave']) / min(len(c['clave']), len(e['clave'])) > REGLAS['parecido_max'] for e in elegidos):
                continue
            elegidos.append(c)
        tickets.extend(elegidos)
    cont = {}
    for t in tickets:
        cont[t['tier']] = cont.get(t['tier'], 0) + 1
        t['id'] = '%s%d' % (t['tier'][0].upper(), cont[t['tier']])
        t['title'] = 'Fútbol Props Mix'
        del t['clave']
        print('   GAMBETA billete %-4s %-9s x%-9.1f %2d selecciones (%d publicadas)'
              % (t['id'], t['tier'], t['total_odds'], len(t['legs']), round(t.pop('pub') * len(t['legs']))))
    print('   GAMBETA: %d billetes' % len(tickets))
    return tickets


def instalar(g, eventos, parecido, resoluble=None, crudos=None, escudos_de=None):
    """Reemplaza generate_live.build_tickets. `eventos` = {sportEventId: evento del feed}."""
    import time
    cache = {}

    def build_tickets(pool):
        if 'picks' not in cache:
            cache['picks'] = traer(time.time())
        return armar(cruzar(cache['picks'], pool, eventos, g, parecido, resoluble, crudos, escudos_de))

    g.build_tickets = build_tickets
