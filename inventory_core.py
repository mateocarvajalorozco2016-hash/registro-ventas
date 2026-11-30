"""Operaciones de venta e inventario de Registro de Ventas.

La conexión se entrega con una transacción abierta (BEGIN IMMEDIATE).
La función NO hace COMMIT: el llamador confirma todo junto o revierte todo.
Los lotes se consumen por orden de entrada; varios costos quedan en el mismo
producto y precio de venta.
"""
from datetime import datetime


def record_sale(conn, items, *, received=0, discount=0, credit_client_id=None):
    """Registra una venta y descuenta stock de forma atómica.

    items: iterable de (producto_id, cantidad). Devuelve (venta_id, total).
    El llamador debe ejecutar BEGIN IMMEDIATE, luego COMMIT o ROLLBACK.
    """
    if not conn.in_transaction:
        raise RuntimeError("La venta debe guardarse dentro de una transacción.")
    merged = {}
    for product_id, quantity in items:
        pid, qty = int(product_id), int(quantity)
        if qty <= 0:
            raise ValueError("La cantidad debe ser mayor que cero.")
        merged[pid] = merged.get(pid, 0) + qty
    if not merged:
        raise ValueError("Agrega al menos un producto.")

    products = []
    subtotal = 0
    for pid, qty in merged.items():
        row = conn.execute(
            "SELECT nombre,precio FROM productos WHERE id=?", (pid,)
        ).fetchone()
        if row is None:
            raise ValueError("Uno de los productos ya no existe.")
        name, price = row[0], int(row[1])
        available = conn.execute(
            "SELECT COALESCE(SUM(cantidad_restante),0) "
            "FROM lotes_inventario WHERE producto_id=?", (pid,)
        ).fetchone()[0]
        if qty > available:
            raise ValueError(
                f"No hay suficientes unidades de {name}. "
                f"Quedan {available} y necesitas {qty}."
            )
        subtotal += price * qty
        products.append((pid, name, price, qty))

    discount, received = int(discount), int(received)
    if discount < 0 or discount > subtotal:
        raise ValueError("El descuento no es válido.")
    total = subtotal - discount
    is_credit = credit_client_id is not None
    if is_credit:
        client = conn.execute(
            "SELECT id FROM clientes WHERE id=?", (int(credit_client_id),)
        ).fetchone()
        if client is None:
            raise ValueError("El cliente no existe.")
        received = 0
    elif received < total:
        raise ValueError("El dinero recibido no alcanza para la venta.")

    now = datetime.now().isoformat(sep=" ", timespec="seconds")
    cur = conn.execute(
        "INSERT INTO ventas(fecha,total,recibido,cambio,descuento,tipo) "
        "VALUES(?,?,?,?,?,?)",
        (now, total, received, max(0, received - total),
         discount, "FIADO" if is_credit else "CONTADO")
    )
    sale_id = cur.lastrowid
    for pid, name, price, qty in products:
        conn.execute(
            "INSERT INTO detalle(venta_id,nombre,cantidad,precio) VALUES(?,?,?,?)",
            (sale_id, name, qty, price)
        )
        pending = qty
        lots = conn.execute(
            "SELECT id,cantidad_restante,costo_unitario FROM lotes_inventario "
            "WHERE producto_id=? AND cantidad_restante>0 ORDER BY id", (pid,)
        ).fetchall()
        for lot_id, remaining, cost in lots:
            taken = min(pending, remaining)
            conn.execute(
                "UPDATE lotes_inventario "
                "SET cantidad_restante=cantidad_restante-? WHERE id=?",
                (taken, lot_id)
            )
            conn.execute(
                "INSERT INTO salidas_inventario"
                "(venta_id,lote_id,producto_id,cantidad,costo_unitario) "
                "VALUES(?,?,?,?,?)",
                (sale_id, lot_id, pid, taken, cost)
            )
            pending -= taken
            if pending == 0:
                break
        if pending != 0:
            # Defensa adicional: nunca confirmar una venta sin existencias.
            raise RuntimeError("El inventario cambió durante la venta.")

    if is_credit and total:
        description = ", ".join(f"{qty}× {name}" for _, name, _, qty in products)
        conn.execute(
            "INSERT INTO movimientos_clientes"
            "(cliente_id,fecha,tipo,monto,concepto) VALUES(?,?,?,?,?)",
            (int(credit_client_id), now, "FIADO", total, description)
        )
    return sale_id, total
