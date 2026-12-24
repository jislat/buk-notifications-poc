# Modelo de datos

Detalle de cada tabla y sus campos. Los anexos que se mencionan son los del documento técnico.

![Modelo de datos](modelo-de-datos.png)

En azul, las tablas que ya tiene la PoC ([`central/schema.sql`](../central/schema.sql)); en gris, las que agrega la solución final, y en
cursiva, los campos nuevos. **PK** es la clave de la fila, **FK** apunta a otra tabla y **UQ** no se puede repetir.
En las tablas, **(+)** indica un campo que agrega la solución final a una tabla de la PoC.

| Tabla | Una fila por | Existe |
| --- | --- | --- |
| [`notification_requests`](#notification_requests) | llamada a `send()` | En la PoC |
| [`notifications`](#notifications) | persona | En la PoC |
| [`deliveries`](#deliveries) | persona y canal | En la PoC |
| [`delivery_events`](#delivery_events) | cambio de estado | En la PoC |
| [`channels`](#channels) | canal | En la PoC |
| [`company_settings`](#company_settings) | empresa | En la PoC |
| [`notification_types`](#notification_types) | tipo de aviso | Solución final |
| [`channel_templates`](#channel_templates) | versión de un texto | Solución final |
| [`category_policies`](#category_policies) | categoría | Solución final |
| [`category_channels`](#category_channels) | canal de cada categoría | Solución final |
| [`notification_schedules`](#notification_schedules) | programación o regla de evento | Solución final |
| [`user_settings`](#user_settings) | persona con un espaciado propio | Solución final |
| [`user_preferences`](#user_preferences) | categoría o canal desactivado | A futuro |

## El recorrido de un aviso

### notification_requests

*En la PoC.* Registra cada llamada a `send()`, tal como llegó. Existe para responder quién pidió un aviso, desde qué módulo y con qué datos, incluso si después no se envió nada.

**Cuándo se usa:** La crea `send()`, antes que las demás, y no se modifica. Si todos los destinatarios eran repetidos, la fila igual queda.

**Ejemplo:** Una jefa crea la encuesta Clima 2026 para Ana y Pedro: una fila, con `source` = clima y `triggered_by` = su usuario.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `id` | bigint | Identificador. PK |
| `company_id` | bigint | Empresa de los destinatarios. Es una sola por llamada |
| `type_key` | texto | Tipo de aviso, como `birthday` |
| `source` | texto | Módulo que llamó, como `clima`. Lo informa quien llama; en la final se completa solo |
| `triggered_by` | texto | Usuario o proceso que lo originó, como `tarea-diaria` |
| `data` | jsonb | Datos que se usaron para completar el texto |
| `created_at` | fecha y hora | Cuándo se llamó a `send()` |

### notifications

*En la PoC.* Representa lo que se le quiere comunicar a una persona, sin importar por dónde. Está separada de los envíos porque un mismo aviso puede salir por varios canales y sigue siendo uno solo: por eso los repetidos y el espaciado se controlan aquí.

**Cuándo se usa:** La crea `send()`, una por destinatario. Si el aviso ya existía, la base rechaza la fila y la repetición se anota en el historial del anterior. El worker solo modifica `counted_at`.

**Ejemplo:** La encuesta a Ana y Pedro crea dos filas. Si se vuelve a pedir con el mismo `idempotency_id`, no crea ninguna.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `id` | bigint | Identificador. PK |
| `request_id` | bigint | Llamada que la creó. FK |
| `company_id` | bigint | Empresa. Se repite para que el historial no cruce tablas |
| `type_key` | texto | Tipo de aviso. Se repite por lo mismo |
| `recipient_id` | bigint | Persona, según su identificador en el monolito |
| `idempotency_id` | uuid | Lo entrega quien llama, igual en cada reintento. UQ con empresa, tipo y persona: el mismo id nunca crea otro aviso |
| `event_key` | texto | De qué trata: se calcula de los datos, como `survey_id=7`. Incluye la hora si fue programada |
| `event_day` | fecha | Día del aviso. Solo en la PoC: con los cuatro campos anteriores forma la UQ de respaldo, por si llega un id nuevo en cada llamada |
| `limited` | booleano | Si cuenta para el espaciado. Falso en lo crítico |
| `counted_at` | fecha y hora | Cuándo ocupó un cupo. Evita contarla dos veces si sale por dos canales o se reintenta |
| `failed_at` | fecha y hora | Cuándo falló por todos sus canales. Devuelve el cupo y las UQ dejan de contarlo, así se puede volver a pedir |
| `created_at` | fecha y hora | Cuándo se registró |

### deliveries

*En la PoC.* Es cada envío concreto: un aviso, a una persona, por un canal. Guarda el estado actual, a dónde va y el texto exacto. Es la tabla con más movimiento, y en la PoC también es la cola de los workers.

**Cuándo se usa:** La crea `send()`, junto con el aviso, incluidos los respaldos en espera. Después la modifica el worker en cada intento. Un índice que solo cubre lo pendiente evita recorrer los envíos ya terminados.

**Ejemplo:** Ana y Pedro, por correo y Slack: cuatro filas. Si falla el correo de Ana, las otras tres no cambian.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `id` | bigint | Identificador. PK. Es lo único que viaja en el mensaje de SQS |
| `notification_id` | bigint | Aviso al que pertenece. FK. Con `channel` forma una UQ: un solo envío por canal |
| `channel` | texto | Canal, como `email` |
| `address` | texto | Dirección en ese canal. Vacía si la persona no tiene |
| `payload` | jsonb | Título y cuerpo exactos que se envían. No cambia aunque después se corrija el texto |
| `priority` | entero | 1 alta, 5 normal, 9 baja. Sale primero el menor |
| `fallback_order` | entero | Lugar en la jerarquía, si es un respaldo |
| `status` | texto | Estado actual (Anexo B) |
| `status_reason` | texto | Por qué quedó así, como "canal apagado" |
| `attempts` | entero | Intentos realizados. Evita que un worker atrasado pise a otro |
| `next_attempt_at` | fecha y hora | Desde cuándo se puede enviar: fecha, reintento o cupo |
| `last_error` | texto | Último error del proveedor, como `HTTP 503` |
| `locked_until` | fecha y hora | Plazo del worker que lo tomó. Si vence, otro lo retoma |
| `sent_at` | fecha y hora | Cuándo lo aceptó el proveedor. No significa que llegó |
| `provider_message_id` | texto | Identificador que entrega el proveedor, para rastrearlo |
| (+) `published_at` | fecha y hora | Cuándo pasó a SQS |

### delivery_events

*En la PoC.* Es el historial de cada envío. `deliveries` dice cómo está ahora; esta tabla dice todo lo que pasó hasta llegar ahí. Es la base de la auditoría.

**Cuándo se usa:** Se agrega una fila en la misma transacción que cambia el estado, así que no pueden contradecirse. Nunca se modifica. Es la que más crece: en la solución final se divide por fecha y se borra según el plazo de retención.

**Ejemplo:** Un correo que falló una vez deja tres filas: en cola, reintento programado con el error 503, y enviado.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `id` | bigint | Identificador. PK |
| `delivery_id` | bigint | Envío al que pertenece. FK |
| `event` | texto | Qué pasó: `queued`, `sent`, `retry_scheduled`, `repeated`… |
| `detail` | texto | Detalle, como el error recibido |
| `occurred_at` | fecha y hora | Cuándo pasó |
| `provider_event_id` | texto | Identificador del evento del proveedor. Evita guardar dos veces la misma confirmación. Se usará con el webhook |

## Las reglas

### channels

*En la PoC.* Permite apagar un canal completo sin desplegar, y lo pone en pausa cuando el proveedor rechaza la clave. Apagar y pausar son distintos: apagado, los envíos se omiten; en pausa, esperan.

**Cuándo se usa:** Una persona la modifica para apagar o encender. El worker la modifica solo para pausar, y la lee antes de cada lote.

**Ejemplo:** SendGrid responde 401: el worker pone `email` en pausa por 60 segundos y vuelve a probar, sin perder avisos.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `key` | texto | Canal, como `email`. PK |
| `enabled` | booleano | Si está encendido. Un canal sin fila se considera encendido |
| `paused_until` | fecha y hora | Hasta cuándo está en pausa, si el proveedor rechazó la clave |
| `pause_reason` | texto | Por qué está en pausa |

### company_settings

*En la PoC.* Guarda las excepciones de una empresa al espaciado estándar: cuántos avisos recibe cada persona y en qué período. La política de Buk rige para todas; solo tienen fila los casos particulares.

**Cuándo se usa:** La modifica un administrador de Buk, por ejemplo tras recibir muchos comentarios de esa empresa. Vale de inmediato para todas sus personas, salvo las que tienen un valor propio en `user_settings`. El worker la lee antes de enviar. En la solución final, una empresa sin fila usa el estándar; en la PoC, no tiene límite.

**Ejemplo:** El estándar es de 3 avisos por hora. Clínica Araucaria reclama que son demasiados: un administrador agrega una fila con 2.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `company_id` | bigint | Empresa. PK |
| `global_daily_limit` | entero | Máximo de avisos por persona al día. Solo en la PoC |
| (+) `max_notifications` | entero | Cuántos avisos puede recibir cada persona de la empresa por período |
| (+) `period` | intervalo | Duración del período, como 1 hora |
| `timezone` | texto | Zona horaria. Define cuándo empieza el día |

### notification_types

*Solución final.* Es el catálogo de los avisos que existen. En la PoC vive solo en el código. Se lleva a la base para listarlos en la web, detener uno y relacionarlo con sus textos y programaciones.

**Cuándo se usa:** Se actualiza sola en cada despliegue, a partir de `define_notification()`. Desde la web solo se cambia `enabled`.

**Ejemplo:** `birthday`, del equipo Personas, en la categoría `celebration`.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `key` | texto | Nombre único del tipo. PK |
| `team` | texto | Equipo dueño, a quien preguntarle si algo falla |
| `category` | texto | Categoría que define sus reglas. FK |
| `priority` | entero | Prioridad con que se crean sus envíos |
| `enabled` | booleano | Permite detener un tipo sin apagar el canal completo |

### channel_templates

*Solución final.* Guarda los textos corregidos desde la web, para que producto o marketing los cambien sin un desarrollador. Si un aviso no tiene fila aquí, se usa el texto del código.

**Cuándo se usa:** Cada cambio agrega una versión; las anteriores se conservan para poder volver. `send()` lee la publicada al armar el aviso, así que lo ya registrado no cambia. Al guardar se valida que las variables existan.

**Ejemplo:** `survey_invite` en correo tiene las versiones 1 y 2; la 2 está publicada. Para SMS tiene una propia, más corta.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `type_key` | texto | Tipo de aviso. FK |
| `channel` | texto | Canal. FK. Permite un texto distinto para SMS y correo |
| `version` | entero | Número de versión. Con los dos anteriores forma la UQ, para poder volver atrás |
| `title, body` | texto | Título y cuerpo, con las variables que definió el equipo |
| `status` | texto | Borrador, publicado o reemplazado. Solo una versión está publicada a la vez |
| `edited_by` | texto | Quién hizo esa versión |

### category_policies

*Solución final.* Reúne en una fila todas las reglas de una categoría. Es la política que acuerdan las áreas, llevada a datos: cambiarla no requiere desplegar.

**Cuándo se usa:** La modifica una persona con permiso. `send()` la lee para reconocer repetidos, y el worker para espaciar y reintentar.

**Ejemplo:** `security`: ventana de 10 minutos, plazo de 8 minutos, sin espaciado y sin poder desactivarla.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `category` | texto | Categoría, como `general`. PK |
| `repeat_window` | intervalo | Tiempo en que un aviso igual se considera repetido |
| `valid_for` | intervalo | Plazo máximo para esperar cupo o reintentar |
| `limited` | booleano | Si se le aplica el espaciado |
| `user_can_disable` | booleano | Si la persona puede desactivarla |

### category_channels

*Solución final.* Dice por qué canales sale cada categoría y cuáles son sus respaldos. Está separada de `category_policies` porque una categoría puede tener varios canales.

**Cuándo se usa:** La modifica una persona con permiso. `send()` la lee para decidir qué envíos crear.

**Ejemplo:** `security` tiene tres filas: correo como principal, WhatsApp como primer respaldo y SMS como segundo.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `category` | texto | Categoría. FK. Con `channel` forma una UQ |
| `channel` | texto | Canal. FK |
| `is_fallback` | booleano | Falso si sale siempre; verdadero si es un respaldo |
| `fallback_order` | entero | Orden en que se intentan los respaldos: 1, 2… |

### notification_schedules

*Solución final.* Guarda lo que se lanza solo, por fecha o por un evento de negocio. Guarda la regla y no cada ocasión: un aviso diario durante un año es una fila, no 365.

**Cuándo se usa:** La crean los equipos con `schedule()` u `on_event()`. El programador busca las vencidas, llama a `send()` y avanza `next_run_at`. Lo ya enviado queda en el historial.

**Ejemplo:** Un recordatorio el primer lunes de cada mes: `FREQ=MONTHLY;BYDAY=1MO`, con `next_run_at` el 4 de enero a las 6:00.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `id` | bigint | Identificador. PK |
| `type_key` | texto | Aviso que lanza. FK |
| `audience` | texto | Función que entrega los destinatarios en cada ocasión |
| `rrule` | texto | Regla de recurrencia. Vacía si es una fecha única |
| `starts_at` | fecha y hora | Primera ocasión, desde la que se calculan las demás |
| `timezone` | texto | Zona horaria de la regla, para respetar el horario de verano |
| `event` | texto | Evento que la lanza, si no es por fecha |
| `min_interval` | intervalo | Tiempo mínimo entre dos avisos a la misma persona |
| `next_run_at` | fecha y hora | Próxima ocasión. Vacía cuando la recurrencia termina |

### user_settings

*Solución final.* Guarda la excepción de una persona, cuando necesita un espaciado distinto al de su empresa. Es para casos puntuales, no una preferencia que cada uno elija.

**Cuándo se usa:** La modifica solo un administrador de Buk. El worker busca primero aquí; si no hay fila, usa la de la empresa, y si tampoco hay, el estándar. Así no se copia un valor a cada persona, y quien entra a la empresa ya tiene uno.

**Ejemplo:** Ana reclama que recibe demasiados avisos, y un administrador le deja 1 por hora. Si después su empresa cambia a 5, Ana sigue en 1 y los demás pasan a 5.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `company_id` | bigint | Empresa de la persona. PK, junto con `recipient_id` |
| `recipient_id` | bigint | Persona, según su identificador en el monolito. PK |
| `max_notifications` | entero | Cuántos avisos puede recibir por período |
| `period` | intervalo | Duración del período, como 1 hora |

### user_preferences

*A futuro.* Guarda lo que cada persona eligió no recibir, si su categoría lo permite.

**Cuándo se usa:** La persona la modifica desde su configuración. El worker la leería antes de enviar.

**Ejemplo:** Ana desactiva las celebraciones por correo.

| Campo | Tipo | Para qué |
| --- | --- | --- |
| `company_id` | bigint | Empresa |
| `recipient_id` | bigint | Persona |
| `category` | texto | Categoría. FK |
| `channel` | texto | Canal. FK. Con los tres anteriores forma la UQ |
| `enabled` | booleano | Falso si no quiere recibirla |
