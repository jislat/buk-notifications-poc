"""Más equipos del monolito, para simular que varios escriben a la misma persona."""
from central import define_notification

BenefitNotification = define_notification(
    key="new_benefit",
    team="beneficios",
    category="general",
    title="Tienes un nuevo beneficio",
    body="Hola {first_name}, ya puedes usar: {benefit}.",
    event_key="benefit:{benefit}",
)

VacationNotification = define_notification(
    key="vacation_balance",
    team="vacaciones",
    category="general",
    title="Te quedan {days} días de vacaciones",
    body="Hola {first_name}, recuerda planificarlos antes de fin de año.",
    event_key="vacation:{year}",
)

CourseNotification = define_notification(
    key="course_assigned",
    team="capacitacion",
    category="general",
    title="Nuevo curso: {course}",
    body="Hola {first_name}, te asignaron un curso.",
    event_key="course:{course}",
)

NewsNotification = define_notification(
    key="newsletter",
    team="comunicaciones",
    category="general",
    title="Noticias de {month}",
    body="Hola {first_name}, esto pasó en la empresa este mes.",
    event_key="news:{month}",
)
