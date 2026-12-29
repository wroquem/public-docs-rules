// Migración ilustrativa.
db.orders.createIndex({ orderId: 1 }, { unique: true });
