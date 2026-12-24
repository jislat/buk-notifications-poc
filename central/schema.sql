-- Interruptor por canal. Un canal sin fila está encendido
CREATE TABLE IF NOT EXISTS channels (
    key     text PRIMARY KEY,
    enabled boolean NOT NULL,
    paused_until timestamptz,  -- el proveedor rechaza la clave: los envíos esperan
    pause_reason text
);

-- Reglas por empresa. Sin fila, no hay límite
CREATE TABLE IF NOT EXISTS company_settings (
    company_id         bigint PRIMARY KEY,
    global_daily_limit integer CHECK (global_daily_limit > 0),  -- avisos por persona, de todos los equipos
    timezone           text NOT NULL DEFAULT 'America/Santiago'  -- define cuándo empieza el día
);

-- Una fila por llamada a send()
CREATE TABLE IF NOT EXISTS notification_requests (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    company_id   bigint NOT NULL,
    type_key     text NOT NULL,
    source       text,                       -- módulo que llamó
    triggered_by text,                       -- usuario o proceso que lo originó
    data         jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Una fila por persona: qué se le quiere decir
CREATE TABLE IF NOT EXISTS notifications (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id   bigint NOT NULL REFERENCES notification_requests(id),
    company_id   bigint NOT NULL,
    type_key     text NOT NULL,
    recipient_id bigint NOT NULL,
    event_key    text NOT NULL,              -- de qué trata: sus datos, como survey_id=7
    event_day    date NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    limited      boolean NOT NULL DEFAULT true,  -- falso si es crítica: no cuenta para el límite diario
    counted_at   timestamptz,                    -- cuándo ocupó un cupo del día
    idempotency_id uuid,                         -- lo entrega quien llama; igual en cada reintento
    failed_at    timestamptz                     -- falló por todos sus canales: no gasta cupo y se puede volver a pedir
);
CREATE INDEX IF NOT EXISTS notifications_history
    ON notifications (company_id, recipient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS notifications_recent ON notifications (company_id, created_at DESC);

-- Una fila por canal: cada envío. Es a la vez la cola del worker
CREATE TABLE IF NOT EXISTS deliveries (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    notification_id     bigint NOT NULL REFERENCES notifications(id),
    channel             text NOT NULL,
    address             text,
    payload             jsonb NOT NULL,      -- contenido exacto, para auditar
    priority            smallint NOT NULL,   -- 1 alta, 5 normal, 9 baja
    status              text NOT NULL CHECK (status IN
        ('standby', 'unused', 'pending', 'processing', 'sent', 'delivered', 'bounced', 'failed', 'skipped',
                 'no_address')),
    status_reason       text,
    attempts            integer NOT NULL DEFAULT 0,
    last_error          text,
    next_attempt_at     timestamptz NOT NULL DEFAULT now(),
    locked_until        timestamptz,
    sent_at             timestamptz,
    provider_message_id text,
    fallback_order      smallint,            -- lugar en la jerarquía, si es un respaldo
    UNIQUE (notification_id, channel)
);
-- Bases creadas con versiones anteriores
ALTER TABLE channels
    ADD COLUMN IF NOT EXISTS paused_until timestamptz,
    ADD COLUMN IF NOT EXISTS pause_reason text;
ALTER TABLE notifications
    DROP CONSTRAINT IF EXISTS notifications_company_id_type_key_recipient_id_event_key_key,
    ADD COLUMN IF NOT EXISTS event_day date,
    ADD COLUMN IF NOT EXISTS limited boolean NOT NULL DEFAULT true,
    ADD COLUMN IF NOT EXISTS counted_at timestamptz,
    ADD COLUMN IF NOT EXISTS idempotency_id uuid,
    ADD COLUMN IF NOT EXISTS failed_at timestamptz;
UPDATE notifications SET event_day = (created_at AT TIME ZONE 'America/Santiago')::date WHERE event_day IS NULL;
ALTER TABLE notifications
    ALTER COLUMN event_day SET NOT NULL,
    DROP CONSTRAINT IF EXISTS notifications_once;
DROP INDEX IF EXISTS notifications_once_by_id, notifications_once_by_idempotency_id;
-- Evitan duplicados aunque send() se llame dos veces a la vez. Lo que falló no cuenta: a la persona no le llegó nada.
-- 1. El mismo id no crea dos veces el aviso para una persona, aunque cambien los datos o el día
CREATE UNIQUE INDEX IF NOT EXISTS notifications_same_id
    ON notifications (company_id, type_key, recipient_id, idempotency_id) WHERE failed_at IS NULL;
-- 2. De respaldo, los mismos datos el mismo día
CREATE UNIQUE INDEX IF NOT EXISTS notifications_same_data
    ON notifications (company_id, type_key, recipient_id, event_key, event_day) WHERE failed_at IS NULL;
ALTER TABLE deliveries ADD COLUMN IF NOT EXISTS fallback_order smallint;
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint
                   WHERE conrelid = 'deliveries'::regclass AND conname = 'deliveries_status_check'
                     AND pg_get_constraintdef(oid) LIKE '%no_address%') THEN
        ALTER TABLE deliveries
            DROP CONSTRAINT deliveries_status_check,
            ADD CONSTRAINT deliveries_status_check CHECK (status IN
                ('standby', 'unused', 'pending', 'processing', 'sent', 'delivered', 'bounced', 'failed', 'skipped',
                 'no_address'));
        UPDATE deliveries s SET status = 'unused' WHERE status = 'standby' AND EXISTS (
            SELECT FROM deliveries d WHERE d.notification_id = s.notification_id AND d.status = 'sent');
        UPDATE deliveries SET status = 'no_address' WHERE status = 'skipped' AND address IS NULL;
    END IF;
END $$;
UPDATE notifications n SET failed_at = now(), counted_at = NULL
WHERE failed_at IS NULL AND EXISTS (SELECT FROM deliveries WHERE notification_id = n.id AND status = 'failed')
  AND NOT EXISTS (SELECT FROM deliveries WHERE notification_id = n.id
                  AND status IN ('standby', 'pending', 'processing', 'sent', 'delivered'));
-- Índice parcial: la cola no recorre el historial ya terminado
CREATE INDEX IF NOT EXISTS deliveries_queue
    ON deliveries (priority, id) WHERE status IN ('pending', 'processing');

-- Historial: solo se agregan filas, nunca se modifican
CREATE TABLE IF NOT EXISTS delivery_events (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    delivery_id       bigint NOT NULL REFERENCES deliveries(id),
    event             text NOT NULL,
    detail            text,
    provider_event_id text,                  -- sg_event_id del webhook (diseñado, no implementado)
    occurred_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (provider_event_id, occurred_at)
);
CREATE INDEX IF NOT EXISTS delivery_events_delivery ON delivery_events (delivery_id);
