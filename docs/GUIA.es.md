# Guía rápida en español

## Instalación

Copiá [TransactionManager.lua](../TransactionManager.lua) en un ModuleScript llamado TransactionManager dentro de ServerScriptService.

```lua
local TM = require(script.Parent.TransactionManager)
local wallet = TM.new({Coins = 1000}, 0, {Sword = 1})

local purchase = {
    Id = "compra-001",
    ExpectedRevision = wallet:GetRevision(),
    Changes = {Coins = -500, Sword = 1},
    Expect = {Sword = 0},
}

local ok, status = wallet:Apply(purchase)
if ok and status == "applied" then
    print(wallet:Get("Coins"), wallet:Get("Sword")) -- 500, 1
end
```

Se aplican todos los cambios o ninguno. Require comprueba mínimos antes; Expect, cantidades exactas antes; Limit, máximos después. Los topes permanentes se aplican siempre. Construí las operaciones en el servidor: no confíes al cliente el precio, ID, cambios ni revisión.

Reintentá exactamente el pedido original. Replayed confirma un recibo retenido sin repetir efectos. Los 32 comprobantes más recientes son consultables; un ID antiguo puede haber sido expulsado. No rebases un reintento incierto.

## Test en Studio

Importá [TransactionManagerTest.rbxmx](../TransactionManagerTest.rbxmx) en ServerScriptService de un Baseplate privado y presioná F5. Resultado esperado: [TransactionManager TEST] PASS: 22 checks. El mantenedor informó que pasó. Retirá el modelo antes de publicar.

## Guardado

Usá tu sistema de persistencia con una sesión exclusiva. Cargá con TM.restore(record, serverCaps). Al cerrar, detené nuevas solicitudes, llamá a wallet:Close() y guardá wallet:Checkpoint() completo. Snapshot no contiene toda la información. No resetees perfiles inválidos automáticamente. Los guardados de esquema 1 se migran con topes vacíos; consultá la API para migraciones de política.

No incluye DataStore, atomicidad entre jugadores, garantía ante caídas ni compras de Robux. Sólo transacciones de un perfil en memoria.

[API completa](API.md) · [Integración de tiendas](SHOP_INTEGRATION.md) · [Pruebas](../tests/README.md).
