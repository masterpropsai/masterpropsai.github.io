#!/usr/bin/env python3
"""Modo ESTRICTO (4-dic-2026, pedido de Mauro): el filtro de gambeta.ai aplicado a MasterProps.

Por que: medido del 26-nov al 3-dic, el armado normal no le gana a la casa (cada tipo de
seleccion rinde entre -3 % y -12 %, el margen de DBbet). El modelo de goles se ajusta con las
mismas cuotas de la casa, asi que no puede encontrar ventaja contra ella.

Que hace: un billete solo lleva selecciones cuya ventaja se pudo MEDIR contra el precio justo
de Pinnacle o de un exchange (sin margen), con las mismas reglas que "Goles por precio de
Pinnacle" de gambeta.ai (GB_GOLES_PIN en su worker):
  * mercados: resultado (1X2) y goles del partido, con la linea exacta;
  * ventaja entre +2 % y +10 % (mas de 10 % suele ser un cruce mal hecho o una cuota vieja);
  * probabilidad justa de 50 % o mas;
  * una seleccion por partido (la de mayor ventaja).
Lo que no se puede medir NO entra. Salen pocos billetes y cortos; hay dias sin ninguno.

Se enciende con MP_ESTRICTO=1 (mp_build.py lo engancha). Apagado, no cambia nada.
"""
import itertools
import math
import os

REGLAS = {
    'edge_min': 0.02,
    'edge_max': 0.10,
    'prob_min': 0.50,
    'max_patas': 3,          # billetes de 1, 2 o 3 selecciones
    'max_billetes': 6,       # por tanda (hoy / manana)
    'max_por_seleccion': 3,  # una misma seleccion no aparece en mas de 3 billetes
}


def encendido():
    return os.environ.get('MP_ESTRICTO', '') == '1'


def solo_pinnacle(MarketIntel):
    """true_edge devuelve ventaja solo si el precio justo sale de Pinnacle/exchange.
    El consenso de casas comunes no alcanza para decir que hay ventaja."""
    original = MarketIntel.true_edge

    def true_edge(self, home, away, market_type, outcome_name, param, dbbet_odds):
        e = original(self, home, away, market_type, outcome_name, param, dbbet_odds)
        if e is None:
            return None
        ev = self._evento(home, away)
        eid, inv = ev
        if market_type == 'h2h':
            rol = 'draw' if outcome_name == 'Draw' else (
                ('away' if inv else 'home') if outcome_name == home else ('home' if inv else 'away'))
            linea = ''
        else:
            rol, linea = (outcome_name or '').lower(), '%g' % float(param)
        entry = self.sharp_odds.get(f"{eid}|{market_type}|{rol}|{linea}") or {}
        return e if entry.get('fuente') == 'sharp' else None

    MarketIntel.true_edge = true_edge


def candidatas(pool, verbose=True):
    """Selecciones que pasan las reglas: unicas, una por partido, de mayor a menor ventaja."""
    vistas, medidas, por_partido = set(), 0, {}
    motivos = {'sin precio de Pinnacle': 0, 'ventaja menor a +2%': 0, 'ventaja mayor a +10%': 0,
               'probabilidad menor a 50%': 0}
    for p in pool:
        k = (p['player'], p['prop'])
        if k in vistas:
            continue
        vistas.add(k)
        e = p.get('sharp_edge')
        if e is None:
            motivos['sin precio de Pinnacle'] += 1
            continue
        medidas += 1
        prob = (e + 1.0) / p['odd']
        if e < REGLAS['edge_min']:
            motivos['ventaja menor a +2%'] += 1
        elif e > REGLAS['edge_max']:
            motivos['ventaja mayor a +10%'] += 1
        elif prob < REGLAS['prob_min']:
            motivos['probabilidad menor a 50%'] += 1
        else:
            q = dict(p, prob_justa=round(prob, 4), edge=round(e, 4))
            mk = p.get('match_key') or p['match']
            if mk not in por_partido or e > por_partido[mk]['sharp_edge']:
                por_partido[mk] = q
    ok = sorted(por_partido.values(), key=lambda p: -p['sharp_edge'])
    if verbose:
        print('   ESTRICTO: %d selecciones unicas, %d medidas contra Pinnacle, %d pasan'
              % (len(vistas), medidas, len(ok)))
        for m, n in motivos.items():
            print('   ESTRICTO   afuera por %s: %d' % (m, n))
        for p in ok:
            print('   ESTRICTO   + %s | %s | cuota %.2f | precio justo %.2f | ventaja %+.1f%%'
                  % (p['player'][:34], p['prop'][:30], p['odd'], 1.0 / p['prob_justa'], 100 * p['sharp_edge']))
    return ok


def build_tickets(pool):
    """Reemplaza a generate_live.build_tickets cuando el modo estricto esta encendido."""
    sel = candidatas(pool)
    combos = []
    for n in range(1, min(REGLAS['max_patas'], len(sel)) + 1):
        for c in itertools.combinations(sel, n):
            combos.append(c)
    # Primero los billetes mas largos que se puedan armar y, a igual largo, los de mayor ventaja.
    combos.sort(key=lambda c: (-len(c), -sum(p['sharp_edge'] for p in c) / len(c)))
    usos, tickets = {}, []
    for c in combos:
        if len(tickets) >= REGLAS['max_billetes']:
            break
        if any(usos.get(id(p), 0) >= REGLAS['max_por_seleccion'] for p in c):
            continue
        for p in c:
            usos[id(p)] = usos.get(id(p), 0) + 1
        total = round(math.prod(p['odd'] for p in c), 2)
        avg = sum(p['sharp_edge'] for p in c) / len(c)
        tickets.append({
            'tier': 'shark' if total >= 10 else 'hunter',
            'legs': list(c),
            'total_odds': total,
            'confidence': 5,
            'model_score': round(max(0.0, min(10.0, (avg + 0.15) / 0.25 * 10)), 1),
            'avg_edge': round(avg, 4),
            'model_coverage': 1.0,
        })
    tickets.sort(key=lambda t: -t['total_odds'])
    cont = {}
    for t in tickets:
        cont[t['tier']] = cont.get(t['tier'], 0) + 1
        t['id'] = '%s%d' % (t['tier'][0].upper(), cont[t['tier']])
        t['title'] = 'Fútbol · ventaja medida'
        print('   ESTRICTO billete %s x%.2f (%d selecciones, ventaja media %+.1f%%)'
              % (t['id'], t['total_odds'], len(t['legs']), 100 * t['avg_edge']))
    print('   ESTRICTO: %d billetes' % len(tickets))
    return tickets
