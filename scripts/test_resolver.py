#!/usr/bin/env python3
"""Gate: una devolucion nunca se cuenta como acierto, y las combinadas no se publican.

Hasta el 4-dic-2026 el resolver devolvia 'won' cuando la casa devuelve la apuesta (linea
entera exacta: "Menos de 2 goles" y salen 2). Eso inflaba el record publicado: los billetes
"ganados" con una pata devuelta figuraban con la cuota entera.
"""
import os, sys
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)
import auto_resolve as ar
import mp_diario as d

fallos = []


def igual(nombre, real, esperado):
    if real != esperado:
        fallos.append('%s: dio %r, se esperaba %r' % (nombre, real, esperado))


T, H = ar._asian_total, ar._asian_handicap
igual('menos de 2 con 2 goles', T(2, 2, '<'), 'push')
igual('mas de 2 con 2 goles', T(2, 2, '>'), 'push')
igual('menos de 2 con 1 gol', T(1, 2, '<'), 'won')
igual('menos de 2 con 3 goles', T(3, 2, '<'), 'lost')
igual('menos de 2.25 con 2 (media ganada)', T(2, 2.25, '<'), 'won')
igual('menos de 1.75 con 2 (media perdida)', T(2, 1.75, '<'), 'lost')
igual('mas de 2.25 con 2 (media perdida)', T(2, 2.25, '>'), 'lost')
igual('mas de 1.75 con 2 (media ganada)', T(2, 1.75, '>'), 'won')
igual('handicap 0 empatado', H(1, 1, 0), 'push')
igual('handicap -1 gana por uno', H(2, 1, -1), 'push')
igual('handicap +0.25 empatado', H(1, 1, 0.25), 'won')
igual('handicap -0.25 empatado', H(1, 1, -0.25), 'lost')

r = {'local_goals': 1, 'visitor_goals': 1, 'ht_local': 0, 'ht_visitor': 0, 'goal_scorers': []}
igual('prop: menos de 2 goles con 1-1', d.resolver_prop('Menos de 2 goles', r, 'A', 'B'), 'push')
igual('prop: menos de 1 goles de A con 1-1', d.resolver_prop('Menos de 1 goles de A', r, 'A', 'B'), 'push')
igual('prop: menos de 2.5 goles con 1-1', d.resolver_prop('Menos de 2.5 goles', r, 'A', 'B'), 'won')

# Mercados del modo Gambeta: empate y doble oportunidad
igual('empate con 1-1', d.resolver_prop('Empate', r, 'A', 'B'), 'won')
igual('gana A o empate con 1-1', d.resolver_prop('Gana A o Empate', r, 'A', 'B'), 'won')
igual('gana cualquiera con 1-1', d.resolver_prop('Gana cualquiera de los dos', r, 'A', 'B'), 'lost')
r2 = dict(r, local_goals=0, visitor_goals=2)
igual('empate con 0-2', d.resolver_prop('Empate', r2, 'A', 'B'), 'lost')
igual('gana A o empate con 0-2', d.resolver_prop('Gana A o Empate', r2, 'A', 'B'), 'lost')
igual('gana B o empate con 0-2', d.resolver_prop('Gana B o Empate', r2, 'A', 'B'), 'won')
for pl, p in (('A vs B', 'Empate'), ('(BBB vs) Aaa', 'Gana Aaa o Empate'), ('A vs B', 'Gana cualquiera de los dos')):
    igual('se puede cerrar: ' + p, d.resoluble(pl, p), True)

for p in ('Chelsea Gana y Más de 2.5 goles', 'Bologna No pierde y Menos de 2.5 goles',
          'Cruz Azul No pierde y Más de 1.5 goles - No'):
    igual('combinada: ' + p, d.es_combinada(p), True)
for p in ('Gana Chelsea', 'Más de 2.5 goles', 'Menos de 1.5 goles de Chelsea', 'HÁ Chelsea -1', 'Total Impar'):
    igual('simple: ' + p, d.es_combinada(p), False)

if 'es_combinada' not in open(os.path.join(BASE, 'mp_build.py'), encoding='utf-8').read():
    fallos.append('mp_build.py ya no saca las combinadas del armado')

if fallos:
    print('test_resolver: %d fallo(s)' % len(fallos))
    for f in fallos:
        print('  -', f)
    sys.exit(1)
print('test_resolver OK')
