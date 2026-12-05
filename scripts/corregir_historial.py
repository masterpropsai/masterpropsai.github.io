#!/usr/bin/env python3
"""Vuelve a cerrar los dias ya publicados con el resolver corregido (5-dic-2026, OK de Mauro).

Hasta el 4-dic el resolver marcaba como ACIERTO cada seleccion donde la casa devuelve la
apuesta (linea entera exacta) y la media perdida de las lineas de cuarto. Este script vuelve
a pedir los marcadores a ESPN para cada dia del registro, reescribe los resultados de cada
seleccion, rearma esos billetes en history.json (misma fecha de cierre que tenian) y recalcula
stats.json y el historial del sitio. Lo anterior a la reactivacion (sin 'dia') no se toca.

  python scripts/corregir_historial.py            # muestra que cambiaria
  python scripts/corregir_historial.py --apply    # lo escribe
"""
import collections, copy, json, os, re, sys
from datetime import datetime, timezone
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)
import mp_diario as d
import history_lib as hl

aplicar = '--apply' in sys.argv
now = datetime.now(timezone.utc)
hist = hl.load_history()
antes = d.totales(hist)
resumen = []
for dia in d.dias():
    reg = d.leer(dia)
    viejo = hl.parse_leg_results(d.html_de(reg))
    if not viejo:
        continue
    r2 = copy.deepcopy(reg)
    # Dos billetes del mismo dia con el mismo id (Segura y Shark empezaban los dos con 'S'):
    # compartian los resultados de sus selecciones. El segundo pasa a llamarse ...-SG1.
    vistos_id = set()

    def _unico(m):
        i = m.group(1)
        if i in vistos_id:
            nuevo_id = i.replace('-S', '-SG', 1)
            print('   %s: id repetido %s -> %s (se cierra por separado)' % (dia, i, nuevo_id))
            vistos_id.add(nuevo_id)
            return m.group(0).replace(i, nuevo_id, 1)
        vistos_id.add(i)
        return m.group(0)

    r2['tickets_raw'] = re.sub(r"\{ id:'([^']+)'", _unico, r2['tickets_raw'])
    r2['leg_results_js'] = 'const LEG_RESULTS = {\n};'
    d.resolver_dia(r2, now)
    nuevo = hl.parse_leg_results(d.html_de(r2))
    perdidas = [k for k in viejo if k not in nuevo]
    if perdidas:
        # ESPN ya no devuelve ese partido: no se pierde un resultado que estaba cerrado.
        print('%s: %d selecciones que hoy no se pueden volver a cerrar -> el dia queda como estaba' % (dia, len(perdidas)))
        continue
    cambian = sum(1 for k in viejo if viejo[k] != nuevo[k])
    cierres = {t['id']: t.get('resolvedAt') for t in hist['tickets'] if t.get('dia') == dia}
    estado_viejo = {t['id']: t.get('status') for t in hist['tickets'] if t.get('dia') == dia}
    hist['tickets'] = [t for t in hist['tickets'] if t.get('dia') != dia]
    r2['cerrado'] = reg.get('cerrado', False)
    d.archivar(r2, hist)
    movidos = 0
    for t in hist['tickets']:
        if t.get('dia') == dia:
            if cierres.get(t['id']):
                t['resolvedAt'] = cierres[t['id']]
            elif cierres:
                t['resolvedAt'] = collections.Counter(cierres.values()).most_common(1)[0][0]
            if t['id'] in estado_viejo and estado_viejo[t['id']] != t['status']:
                movidos += 1
                print('   %s: %s -> %s' % (t['id'], estado_viejo[t['id']], t['status']))
            if t.get('totalOddsPublicada'):
                print('   %s: ganado, cuota real x%s (publicada x%s)' % (t['id'], t['totalOdds'], t['totalOddsPublicada']))
    faltan = [i for i in cierres if i not in {t['id'] for t in hist['tickets'] if t.get('dia') == dia}]
    if faltan:
        print('   %s: %d billetes que ya no figuran como terminados: %s' % (dia, len(faltan), faltan[:5]))
    resumen.append((dia, len(viejo), cambian, movidos))
    if aplicar:
        d.escribir(r2)

despues = d.totales(hist)
print()
for dia, n, c, m in resumen:
    print('%s  selecciones %4d  corregidas %3d  billetes que cambian de estado %d' % (dia, n, c, m))
print('antes  :', antes)
print('despues:', despues)
if aplicar:
    hl.save_history(hist)
    with open(os.path.join(BASE, 'stats.json'), 'w', encoding='utf-8') as f:
        json.dump(dict(despues, actualizado=now.isoformat(timespec='seconds'), fuente='ESPN'), f, indent=1)
    ultimos = d.dias()
    d.publicar_html(hist, d.leer(ultimos[-1]) if ultimos else None)
    print('escrito: ledger, history.json, stats.json, index.html y template.html')
else:
    print('(sin --apply no se escribio nada)')
