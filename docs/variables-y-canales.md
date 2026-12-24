# Variables y canales

Qué se puede usar al escribir un mensaje y qué pide cada canal. **Diseñado, no implementado**, salvo donde se indica.

**Supuesto:** la central vive en el monolito y puede leer los datos de los demás módulos. Por eso ofrece ella las variables,
y cada módulo solo avisa qué pasó y a quién.

## Variables

La central mantiene un catálogo. La interfaz lo muestra al escribir `@`, y una plantilla con una variable que no existe no
se puede guardar.

| Variable | Qué es | De dónde sale | Disponible |
| --- | --- | --- | --- |
| `first_name`, `last_name` | Nombre y apellido | Persona | Siempre |
| `birth_date` | Fecha de nacimiento | Persona | Siempre |
| `company_name` | Empresa | Empresa | Siempre |
| `contract_number` | Número de contrato | Contrato | Si el evento trae un contrato |
| `survey_name`, `survey_deadline` | Nombre y plazo de la encuesta | Encuesta | Si el evento trae una encuesta |

Las de persona y empresa sirven en cualquier mensaje. Las demás dependen del evento, que entrega solo el id:

```python
publish("contract.ready", recipients=[ana], refs={"contract": 123}, idempotency_id=form_id, conn=conn)
```

Cada variable se declara una vez, en código, con la consulta que la obtiene:

```python
@variable("contract_number", needs="contract")
def contract_number(conn, ids):         # recibe todos los ids del lote: una consulta, no una por persona
    return dict(conn.execute("SELECT id, number FROM contracts WHERE id = ANY(%s)", (ids,)))
```

Las fechas también sirven para programar: "cada año en `birth_date`".

**Reglas del catálogo**

- **Lista cerrada:** solo se ofrece lo declarado. Sueldos, datos de salud y claves no entran.
- **Solo lectura**, y siempre filtrado por la empresa de la persona.
- **El valor se fija al registrar el aviso**, para que la auditoría muestre lo que se envió.
- **Sin valor:** la variable declara un texto alternativo o el aviso no se registra, con su motivo.

**El costo:** la central depende de tablas de otros módulos. Si Contratos cambia la suya, la variable falla. Se cubre con una
prueba por variable, que corre en cada cambio del monolito.

En la PoC, `first_name` viene de la persona y el resto lo entrega quien llama, en `data`.

## Qué pide cada canal

| Canal | Campos | A tener en cuenta |
| --- | --- | --- |
| Correo | Título (asunto) y cuerpo | Admite HTML |
| SMS | Cuerpo | 160 caracteres, o 70 si lleva tildes como "á"; más largo se cobra como varios |
| Slack | Mensaje | El título puede ir en negrita |
| WhatsApp | Cuerpo y botones opcionales | Para iniciar la conversación exige plantillas aprobadas antes |

Se escribe **un mensaje base**, con título y cuerpo, que sirve para todos. Cada adaptador lo acomoda, como ya hace la PoC: el
SMS une los dos y Slack pone el título en negrita. Solo si hace falta, se escribe una versión para un canal, que queda en
`channel_templates`.

Cada adaptador declara lo que necesita, y la interfaz lo usa para pedir los campos y avisar antes de guardar:

```python
class SmsChannel(Channel):
    key = "sms"
    fields = ("body",)
    max_length = 160
```

Hoy el SMS simulado corta en 160 caracteres sin avisar.

## Qué cambiaría en el código

| Dónde | Cambio |
| --- | --- |
| `define_notification()` | Revisa que cada variable del texto exista en el catálogo. Si no, falla al cargar y no al enviar |
| `Channel` | Declara `fields` y `max_length` |
| Catálogo de variables | Nuevo |
| `send()` | Acepta `refs`, los ids del evento. `data` sigue sirviendo |
