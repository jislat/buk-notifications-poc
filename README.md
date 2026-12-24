# Central de notificaciones (PoC)

Un módulo para definir, enviar y auditar notificaciones desde un monolito.

```python
BirthNotification = define_notification(
    key="birthday",
    team="personas",
    category="celebration",
    title="¡Feliz cumpleaños, {first_name}!",
    body="Todo el equipo te desea un gran día.",
    priority="low",
)

BirthNotification.send(recipients=[ana, pedro], idempotency_id=form_id)  # UUID de quien llama
```

`send()` guarda y retorna. Un worker aparte hace los envíos.

## Levantar

Requiere Docker. En un Mac con Homebrew, `./verificar.sh` lo instala si falta, levanta todo y lo prueba.

```bash
docker compose --profile tools build   # construye las imágenes
docker compose up -d                   # base de datos, worker y web
```

## Cómo usarla

El historial parte vacío: se llena con lo que envíes.

1. Abre el **simulador** en <http://localhost:8000/enviar> y elige la empresa, el equipo y las personas. De cada una se ven
   los datos que tiene registrados. Con **Agregar una persona** sumas a alguien real a la empresa, con su correo, teléfono
   y Slack; queda guardado en la base.
2. Apaga un canal, envía y abre el resultado para ver por qué salió por otro. Los cumpleaños no tienen respaldo; las
   alertas pasan a WhatsApp y después a SMS.
3. Envía y míralo en vivo. En "Más pruebas" hay casos borde (spam con límite, proveedor caído y canales apagados) y
   correo real.
4. Revisa el **historial** en <http://localhost:8000>. Filtra por empresa, persona y estado, y abre un envío para ver su
   recorrido.

Otros quince casos, como una clave vencida o un worker que muere, están en `ejemplo/casos.py` y se prueban en `tests/`.
El proveedor simulado tarda 1 segundo para que se alcance a ver (`FAKE_LATENCY_SECONDS`). Las empresas y personas son
ficticias y están en `ejemplo/directorio.py`; la central solo guarda su id. Si el puerto está ocupado, usa
`WEB_PORT=8001 docker compose up -d`.

También se puede usar por consola:

```bash
docker compose run --rm app python -m ejemplo.demo        # encola ejemplos
docker compose logs -f worker                             # ver el procesamiento
docker compose run --rm app python -m ejemplo history 1 1 # auditoría de Ana
docker compose run --rm app python -m ejemplo history 1 3 # Luisa, con reintentos
```

El correo es simulado: cada uno queda como HTML en `outbox/`. Para enviar correos reales,
copia `.env.example` a `.env`, completa los datos de SendGrid y repite `docker compose up -d`.
El remitente debe estar verificado en SendGrid. Las direcciones `@example.com` siguen simuladas.

Para probar, abre "Más pruebas" en el simulador y usa **Correo real**: escribe tu correo y envía, por ejemplo, dos avisos a la vez
para comprobar que llega uno. También se puede por consola:

```bash
docker compose run --rm app python -m ejemplo.correo_real tu@correo.com                  # un aviso
docker compose run --rm app python -m ejemplo.correo_real tu@correo.com --caso equipos   # 2 equipos a la vez, llega 1
docker compose run --rm app python -m ejemplo.correo_real tu@correo.com --caso repetido  # la misma llamada 2 veces, llega 1
```

Otros comandos:

```bash
docker compose run --rm app python -m pytest -q -p no:cacheprovider  # pruebas
docker compose up -d --scale worker=3                                # más workers
docker compose run --rm app python -m ejemplo channel email off      # apagar el correo (on lo enciende)
docker compose run --rm app python -m ejemplo limit 1 3              # máximo 3 avisos al día por persona (0 lo quita)
docker compose down -v                                               # borrar todo
```

## Tecnologías y versiones

| Tecnología | Versión | Para qué | Dónde se fija |
|---|---|---|---|
| Python | 3.14.11 | Lenguaje; la web usa su biblioteca estándar, sin framework | `Dockerfile` |
| PostgreSQL | 17.12 | Datos y cola de la PoC | `docker-compose.yml` |
| psycopg | 3.3.10 | Conexión a PostgreSQL, con SQL directo | `requirements.txt` |
| psycopg-pool | 3.3.4 | Reutilizar conexiones | `requirements.txt` |
| pytest | 9.2.0 | Pruebas | `requirements.txt` |
| SendGrid | API v3 | Envío real de correos, opcional | `central/channels/email.py` |

En el equipo solo hace falta Docker con Compose v2. Para cambiar una versión, edita su archivo y repite
`docker compose --profile tools build && docker compose up -d`.

## Capas

| Archivo | Responsabilidad |
|---|---|
| `central/definition.py` | Definir notificaciones (parte 1.1). No menciona canales |
| `central/service.py` | `send()` (parte 1.2): valida, ordena y guarda |
| `central/policy.py` | Qué canales usa cada categoría, su respaldo y cuándo no enviar |
| `central/repository.py` | Todo el SQL |
| `central/worker.py` | Toma pendientes, envía y reintenta |
| `central/web.py` | Historial en el navegador, de solo lectura. Usa las tipografías libres Urbanist y Nunito Sans (`central/fonts/`) |
| `central/channels/` | Un adaptador por canal |
| `central/schema.sql` | Modelo de datos. Cada tabla y campo se explica en [`docs/modelo-de-datos.md`](docs/modelo-de-datos.md) |
| `ejemplo/` | Módulos del monolito que usan la central, demo y simulador |

## Canales y jerarquía

La central trae solo el correo. `ejemplo/canales.py` agrega Slack, WhatsApp y SMS **simulados**, desde fuera de la
central, para probar varios canales. Las rutas por categoría quedan así:

| Categoría | Canales | Si no se puede |
|---|---|---|
| Celebraciones | Correo | No se envía |
| Encuestas | Correo y Slack a la vez | Sale solo por el otro |
| Seguridad | Correo | WhatsApp y después SMS |
| Generales | Correo | No se envía |

El respaldo se usa cuando el canal está apagado, la persona no tiene esa dirección o el envío falla de forma definitiva.
Mientras queden reintentos, sigue en reserva. Si el aviso sale por otro canal, queda como "No requerido".

Cuando no se envía, el estado dice por qué: **Omitido** es una decisión (canal apagado o límite diario), **Sin dirección** es un dato que
falta en la persona y **Fallido** es un rechazo del proveedor o 5 intentos sin éxito.

### Límite diario

Cada empresa puede fijar un máximo de avisos al día por persona, sumando a todos los equipos. Lo que excede queda como
Omitido, con el motivo; no se guarda para el día siguiente. Un aviso cuenta una vez, aunque salga por dos canales o se
reintente. Solo cuentan los que salen: si falla por todos sus canales, devuelve el cupo. Lo crítico (`limited=False` en `policy.ROUTES`) no se limita ni cuenta. En la demo, Clínica Araucaria
permite 3 y Estudio Lenga, 1.

### Agregar un canal

Las definiciones no cambian. Por ejemplo, para Teams, en `ejemplo/canales.py`:

1. Crear el adaptador. Todo canal hereda de `Channel`; si le falta `send()`, falla al cargar el código:

   ```python
   class TeamsChannel(Channel):
       key = "teams"

       def send(self, message: Message) -> SendResult:
           print(f"Teams a {message.address}: {message.content.title}")
           return SendResult(ok=True)

   CHANNELS["teams"] = TeamsChannel()
   ```

2. Asignarlo a una categoría: `ROUTES["celebration"] = Route(("email", "teams"))`.
3. Entregar la dirección: `person(1, "Ana", email="...", teams="ana")`, en `ejemplo/directorio.py`.

Al guardar, el worker y la web se reinician solos. Si el cambio tiene un error, sigue corriendo la versión anterior y el
error aparece en `docker compose logs worker web`.

## Repetidos y fecha de envío

**Repetidos:** quien llama entrega un `idempotency_id`, un UUID que nace **una vez** en el origen: por ejemplo, al abrir el
formulario. Si aprietan el botón muchas veces o la red reintenta, llega siempre el mismo id y la central ignora los
siguientes, sin vencimiento. Lo garantiza una restricción única en la base. Sin un UUID, `send()` falla y no guarda nada.

- **Tareas sin botón:** el id se deriva del hecho con `uuid5`, para que salga igual si la tarea corre dos veces. Ver
  `ejemplo/personas.py`.
- **Respaldo:** si por error llega un id nuevo en cada llamada, el mismo tipo, a la misma persona, con los mismos `data` y el
  mismo día, también es repetido. Con `send_at` se compara la fecha y hora exactas.
- **Límite:** un id nuevo y datos distintos es un aviso nuevo.

La repetición queda anotada en el historial, con quién la pidió. Un aviso que falló por todos sus canales no cuenta como
repetido: se puede volver a pedir, incluso con el mismo id.

**Fecha:** `send(..., send_at=datetime(2026, 12, 28, 15, 0, tzinfo=ZoneInfo("America/Santiago")))`. El texto y la
dirección quedan fijos al llamar, y todavía no se puede cancelar.

### Cómo se extiende a recurrencia y frecuencia

No está en la PoC. Cuándo y cada cuánto se envía irá en una **programación**, aparte de la definición. Las dos APIs
actuales no cambian: la programación calcula la ocasión y llama a `send()`.

```python
schedule(                              # nueva, por fecha
    ReminderNotification,
    audience=active_employees,         # se evalúa en cada ocasión
    starts_at=datetime(2027, 1, 4, 6, 0, tzinfo=ZoneInfo("America/Santiago")),
    repeats="FREQ=MONTHLY;BYDAY=1MO",  # RRULE; sin esto, es una fecha única
)
on_event("course.progressed", CourseProgressNotification, min_interval=timedelta(days=3))  # nueva, por evento

# Lo que hace por dentro en cada ocasión, con la API de hoy:
ReminderNotification.send(audience(), {"occurrence": "2027-01-04T06:00"}, send_at=occurrence,
                          idempotency_id=uuid5(schedule_id, "2027-01-04T06:00"))
```

Como el id se deriva de la programación y la ocasión, si el programador se ejecuta dos veces la segunda se ignora.

## Supuestos

- **Roles y permisos:** ya están definidos en el monolito, y quien origina una notificación está autorizado a hacerlo.
  La central no los valida; guarda quién la originó (`source` y `triggered_by`), según lo que informa cada módulo.
- **Direcciones:** el monolito entrega el correo y las demás direcciones de cada persona.

## Garantías

- **Sin duplicados al registrar:** si dos llamadas iguales llegan juntas, una restricción única en la base deja pasar una.
- **Junto con el negocio:** con `conn`, el aviso se confirma o se revierte con la entidad (`ejemplo/clima.py`).
- **Varios workers:** no toman el mismo envío a la vez. Si uno muere, otro lo retoma a los 5 minutos.
- **Límite diario exacto:** se cuenta de a un worker por persona, así que no se excede aunque varios envíen a la vez.
- **Clave vencida:** si SendGrid responde 401 o 403, el canal queda en pausa y se prueba cada minuto. Los avisos esperan
  sin gastar intentos; los que tienen respaldo salen por él.
- **Muchas llamadas a la vez:** sin `conn`, `send()` usa un pool de 10 conexiones por proceso (`POOL_SIZE`). Si están
  ocupadas, espera hasta 10 segundos en vez de abrir otra. Con `conn`, usa la del módulo.
- **Límite conocido:** si un worker muere después de que SendGrid acepta el correo y antes de anotarlo, se puede enviar dos veces.

## Diferencia con la solución final

La PoC usa PostgreSQL como cola, para levantarse con un comando y sin cuenta de AWS.
La solución final usa Amazon SQS: un publicador lee las entregas confirmadas y las pasa a la cola,
y los workers reciben de ahí. Las definiciones, `send()`, la política y los canales no cambian.

## Más detalle

- [Modelo de datos](docs/modelo-de-datos.md): cada tabla y campo, con ejemplos.
- [Recurrencia y eventos](docs/recurrencia-y-eventos.md): diseño, no implementado.
- [Variables y canales](docs/variables-y-canales.md): qué se puede usar en un mensaje, diseño.
- [Mediciones](docs/mediciones.md): cuánto soporta la PoC en un equipo local.
- [Historial y simulador](docs/historial-y-simulador.md): capturas.

## Fuera de la PoC

Lanzamiento automático por evento o con recurrencia, ventana de repetidos por categoría, espaciado por período y persona (aquí el
límite es diario y omite el exceso), edición de textos desde la web, confirmación del proveedor (webhook de SendGrid) e
inicio de sesión para el historial. Están diseñados en el documento. Los estados `delivered` y `bounced` ya existen en el modelo para el webhook.
