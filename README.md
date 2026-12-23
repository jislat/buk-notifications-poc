# Central de notificaciones (PoC)

Un módulo para definir, enviar y auditar notificaciones desde un monolito.

```python
BirthNotification = define_notification(
    key="birthday",
    team="personas",
    category="celebration",
    title="¡Feliz cumpleaños, {first_name}!",
    body="Todo el equipo te desea un gran día.",
    event_key="birthday:{year}",   # evita duplicados
    priority="low",
)

BirthNotification.send(recipients=[ana, pedro], data={"year": 2026})
```

`send()` guarda y retorna. Un worker aparte hace los envíos.

## Levantar

Requiere Docker. En un Mac con Homebrew, `./verificar.sh` lo instala si falta, levanta todo y lo prueba.

```bash
docker compose up --build -d                              # base de datos, worker y web
docker compose run --rm app python -m ejemplo.demo        # encola ejemplos
docker compose logs -f worker                             # ver el procesamiento
docker compose run --rm app python -m central history 1 1 # auditoría de Ana
docker compose run --rm app python -m central history 1 3 # Luisa, con reintentos
```

**Simulador:** abre <http://localhost:8000/enviar>. Envía como cada equipo y provoca los casos borde: llamadas
repetidas o simultáneas, proveedor caído, correo inválido, datos faltantes, una transacción que se revierte, el correo
apagado, prioridades y un worker que muere. El resultado se actualiza solo. Funciona únicamente con el correo simulado.

**Historial visual:** abre <http://localhost:8000>. Permite filtrar por empresa, persona y estado, y ver el
recorrido de cada envío. Si el puerto está ocupado, usa `WEB_PORT=8001 docker compose up -d`.

El correo es simulado: cada uno queda como HTML en `outbox/`. Para enviar correos reales,
copia `.env.example` a `.env`, completa los datos de SendGrid y repite `docker compose up -d`.
El remitente debe estar verificado en SendGrid. Para enviar un solo correo de prueba:

```bash
docker compose run --rm app python -m ejemplo.correo_real tu@correo.com
```

Otros comandos:

```bash
docker compose run --rm app python -m pytest -q -p no:cacheprovider  # pruebas
docker compose up -d --scale worker=3                                # más workers
docker compose run --rm app python -m central channel email off      # apagar el correo (on lo enciende)
docker compose down -v                                               # borrar todo
```

## Capas

| Archivo | Responsabilidad |
|---|---|
| `central/definition.py` | Definir notificaciones (parte 1.1). No menciona canales |
| `central/service.py` | `send()` (parte 1.2): valida, ordena y guarda |
| `central/policy.py` | Qué canales usa cada categoría y cuándo no enviar |
| `central/repository.py` | Todo el SQL |
| `central/worker.py` | Toma pendientes, envía y reintenta |
| `central/web.py` | Historial en el navegador, de solo lectura |
| `central/channels/` | Un adaptador por canal |
| `central/schema.sql` | Modelo de datos |
| `ejemplo/` | Módulos del monolito que usan la central, demo y simulador |

## Agregar un canal

Las definiciones no cambian. Por ejemplo, para Slack:

1. Crear `central/channels/slack.py` con el mismo contrato:

   ```python
   from ..models import Message, SendResult


   class SlackChannel:
       key = "slack"

       def send(self, message: Message) -> SendResult:
           print(f"Slack a {message.address}: {message.content.title}")
           return SendResult(ok=True)
   ```

2. Registrarlo en `central/channels/__init__.py`.
3. Agregar `"slack"` a la categoría en `central/policy.py`.
4. Entregar la dirección: `Recipient(1, 1, "Ana", {"email": "...", "slack": "U012ANA"})`.

Después, `docker compose restart worker`.

## Garantías

- **Sin duplicados al registrar:** dos llamadas con el mismo `event_key` crean una sola entrega por persona y canal.
- **Junto con el negocio:** con `conn`, el aviso se confirma o se revierte con la entidad (`ejemplo/clima.py`).
- **Varios workers:** no toman el mismo envío a la vez. Si uno muere, otro lo retoma a los 5 minutos.
- **Límite conocido:** si un worker muere después de que SendGrid acepta el correo y antes de anotarlo, se puede enviar dos veces.

## Diferencia con la solución final

La PoC usa PostgreSQL como cola, para levantarse con un comando y sin cuenta de AWS.
La solución final usa Amazon SQS: un publicador lee las entregas confirmadas y las pasa a la cola,
y los workers reciben de ahí. Las definiciones, `send()`, la política y los canales no cambian.

## Fuera de la PoC

Límites antispam, preferencias, canales de respaldo, webhook de SendGrid e inicio de sesión para el historial.
Están diseñados en el documento. Los estados `delivered` y `bounced` ya existen en el modelo para el webhook.
