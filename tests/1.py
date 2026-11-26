from obb import Game

gta = Game.gta5

if gta.is_running:
    # Ищем любые объекты в радиусе 15 метров вокруг игрока
    objects = gta.world.get_objects(radius=15.0)
    print(f"Найдено объектов: {len(objects)}")

    for obj in objects:
        print(
            f"[{obj.tag}] Хеш: {obj.model_hash_hex} | Дистанция: {obj.distance:5.1f}м | X={obj.x:.1f}, Y={obj.y:.1f}, Z={obj.z:.1f}")