# Recurrencia y eventos

Detalle de los requisitos 2 y 6. **Diseñado, no implementado.**

La definición dice qué se comunica; aquí se dice cuándo y a quién. Se agregan tres funciones, y las APIs 1.1 y 1.2 no
cambian.

```python
schedule(                                    # por fecha
    ReminderNotification,
    audience=active_employees,               # se evalúa en cada ocasión
    starts_at=datetime(2027, 1, 4, 6, 0, tzinfo=ZoneInfo("America/Santiago")),
    repeats="FREQ=MONTHLY;BYDAY=1MO")        # RRULE; sin esto, es una fecha única

on_event("course.progressed",                # por evento de negocio
    CourseProgressNotification,
    min_interval=timedelta(days=3))          # frecuencia máxima por persona

publish("course.progressed",                 # lo llama el módulo, donde guarda el avance
    recipients=[ana], data={"course": "Excel"},
    idempotency_id=form_id, conn=conn)
```

`publish()` va una sola vez, en la función donde se guarda la entidad. Así el aviso se lanza igual si la acción vino de la
web o de la API, y con `conn` solo sale si la acción se confirma.

## La regla de recurrencia

RRULE es el estándar que usan los calendarios (RFC 5545), con librerías que ya lo interpretan.

| Recurrencia | Regla |
| --- | --- |
| Todos los días | `FREQ=DAILY` |
| Primer lunes del mes | `FREQ=MONTHLY;BYDAY=1MO` |
| Miércoles por medio | `FREQ=WEEKLY;INTERVAL=2;BYDAY=WE` |
| 14, 22 y 25 de octubre | `FREQ=YEARLY;BYMONTH=10;BYMONTHDAY=14,22,25` |

## Cómo se apoya en lo que ya existe

Un proceso toma las programaciones vencidas, llama a `send()` con la ocasión en `data` y en `send_at`, y guarda la próxima
fecha:

```python
ReminderNotification.send(audience(), {"occurrence": "2027-01-04T06:00"}, send_at=occurrence,
                          idempotency_id=uuid5(schedule_id, "2027-01-04T06:00"))
```

- **Una fila por programación:** guarda la regla y `next_run_at`, que avanza después de cada envío. Lo ya emitido queda en
  el historial.
- **Calendario:** las fechas de una semana, un mes o un año se calculan desde la regla, sin guardarlas. Las de 1.000
  programaciones en un año tomaron 0,2 segundos.
- **Excepciones:** omitir o mover una sola ocasión se guarda en una tabla aparte, sin cambiar la regla.
- **Sin duplicados:** el `idempotency_id` se deriva de la programación y la ocasión. Repetir el proceso no repite el aviso ni
  frena la ocasión siguiente.
- **Tras una caída:** sale solo la última ocasión perdida, no todas las atrasadas.
- **Frecuencia máxima:** antes de llamar a `send()`, se revisa el último aviso de ese tipo a la persona.

## Qué se probó

Un prototipo con RRULE, que no está en el repositorio, comprobó sobre las APIs actuales que no duplica y que se recupera
tras una caída. Las excepciones, la frecuencia máxima y los eventos no se han probado.
