"""Pruebas del motor de inventario; no necesitan una ventana Tk."""
import tempfile
import unittest
from pathlib import Path
import app
from inventory_core import record_sale


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db = app.DB
        app.DB = Path(self.temp.name) / "ventas.db"
        conn = app.database()
        conn.execute("INSERT INTO productos(nombre,categoria,precio,imagen) VALUES('Gorra','Accesorios',50000,'')")
        self.pid = conn.execute("SELECT id FROM productos").fetchone()[0]
        self.cid = None
        conn.execute("INSERT INTO lotes_inventario(producto_id,fecha,cantidad_inicial,cantidad_restante,costo_unitario) VALUES(?,?,?,?,?)",
                     (self.pid, '2026-01-01', 3, 3, 28000))
        conn.execute("INSERT INTO lotes_inventario(producto_id,fecha,cantidad_inicial,cantidad_restante,costo_unitario) VALUES(?,?,?,?,?)",
                     (self.pid, '2026-01-02', 2, 2, 30000))
        conn.commit()
        conn.close()

    def tearDown(self):
        app.DB = self.original_db
        self.temp.cleanup()

    def test_cost_layers_same_group(self):
        c = app.database()
        self.assertEqual(c.execute("SELECT count(*) FROM productos").fetchone()[0],1)
        c.execute("BEGIN IMMEDIATE")
        sid,total=record_sale(c,[(self.pid,4)],received=200000)
        c.commit()
        self.assertEqual(total,200000)
        self.assertEqual(c.execute("SELECT SUM(cantidad_restante) FROM lotes_inventario").fetchone()[0],1)
        self.assertEqual(c.execute("SELECT SUM(cantidad*costo_unitario) FROM salidas_inventario WHERE venta_id=?", (sid,)).fetchone()[0],114000)
        c.close()

    def test_cannot_oversell(self):
        c=app.database()
        c.execute("BEGIN IMMEDIATE")
        with self.assertRaises(ValueError):
            record_sale(c,[(self.pid,6)],received=300000)
        c.rollback()
        self.assertEqual(c.execute("SELECT count(*) FROM ventas").fetchone()[0],0)
        self.assertEqual(c.execute("SELECT SUM(cantidad_restante) FROM lotes_inventario").fetchone()[0],5)
        c.close()

    def test_discount(self):
        c=app.database()
        c.execute("BEGIN IMMEDIATE")
        sid,total=record_sale(c,[(self.pid,2)],received=100000,discount=10000)
        c.commit()
        self.assertEqual(total,90000)
        self.assertEqual(c.execute("SELECT descuento,cambio,tipo FROM ventas WHERE id=?", (sid,)).fetchone(),(10000,10000,'CONTADO'))
        c.close()

    def test_credit_reduces_stock_and_records_client(self):
        c=app.database()
        c.execute("INSERT INTO clientes(nombre,creado) VALUES('Cliente','2026-01-01')")
        client=c.execute("SELECT id FROM clientes").fetchone()[0]
        c.commit()
        c.execute("BEGIN IMMEDIATE")
        sid,total=record_sale(c,[(self.pid,2)],credit_client_id=client)
        c.commit()
        self.assertEqual(total,100000)
        self.assertEqual(c.execute("SELECT tipo FROM ventas WHERE id=?", (sid,)).fetchone()[0],'FIADO')
        self.assertEqual(c.execute("SELECT SUM(monto) FROM movimientos_clientes WHERE cliente_id=?", (client,)).fetchone()[0],100000)
        self.assertEqual(c.execute("SELECT SUM(cantidad_restante) FROM lotes_inventario").fetchone()[0],3)
        c.close()

    def test_rollback_keeps_inventory(self):
        c=app.database()
        c.execute("BEGIN IMMEDIATE")
        record_sale(c,[(self.pid,2)],received=100000)
        c.rollback()
        self.assertEqual(c.execute("SELECT count(*) FROM ventas").fetchone()[0],0)
        self.assertEqual(c.execute("SELECT SUM(cantidad_restante) FROM lotes_inventario").fetchone()[0],5)
        c.close()


if __name__ == "__main__":
    unittest.main()
