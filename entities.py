"""
Game entity classes: Player, Enemy, Obstacle, and Bullet
"""
import arcade
import random
import math
from typing import List, Tuple, Optional
import config
from utils import (has_line_of_sight, get_distance, get_angle_to_point, 
                   is_point_in_cone, check_collision_circles, cast_ray)
from pathfinding import find_path
from player_animation import AnimatedPlayerSprite


class Obstacle(arcade.SpriteSolidColor):
    """Represents a wall/obstacle in the game."""
    
    def __init__(self, x: float, y: float, width: float, height: float, color=None):
        if color is None:
            color = config.OBSTACLE_COLOR
        super().__init__(int(width), int(height), color)
        self.center_x = x
        self.center_y = y
        self.width = width
        self.height = height
        self.custom_color = color
    
    def draw_colored(self):
        """Draw the obstacle as a colored rectangle with subtle border."""
        # Draw main filled rectangle
        arcade.draw_lrbt_rectangle_filled(
            self.center_x - self.width / 2,  # left
            self.center_x + self.width / 2,  # right
            self.center_y - self.height / 2, # bottom
            self.center_y + self.height / 2, # top
            self.custom_color
        )
        
        # Draw subtle border for depth
        border_color = tuple(max(0, c - 20) for c in self.custom_color[:3])
        arcade.draw_lrbt_rectangle_outline(
            self.center_x - self.width / 2,
            self.center_x + self.width / 2,
            self.center_y - self.height / 2,
            self.center_y + self.height / 2,
            border_color, 2
        )


class Bullet:
    """
    Bullet/projectile fired by enemies.
    """
    
    def __init__(self, x: float, y: float, angle: float, shooter_id: int, speed_multiplier: float = 1.0):
        self.center_x = x
        self.center_y = y
        self.angle = angle  # Direction in degrees
        self.speed = config.BULLET_SPEED
        self.radius = config.BULLET_SIZE
        self.color = config.BULLET_COLOR
        # Scale lifetime inversely with speed_multiplier to maintain same real-time duration
        base_lifetime = config.BULLET_LIFETIME
        self.lifetime = base_lifetime / max(0.1, speed_multiplier)
        self.age = 0
        self.active = True
        self.shooter_id = shooter_id  # ID of enemy that shot this
        
        # Calculate velocity
        angle_rad = math.radians(angle)
        self.velocity_x = math.cos(angle_rad) * self.speed
        self.velocity_y = math.sin(angle_rad) * self.speed
    
    def update(self, obstacles: List['Obstacle'], speed_multiplier: float = 1.0, player: Optional['Player'] = None) -> Tuple[bool, bool]:
        """
        Update bullet position and check for collisions.
        
        Returns:
            Tuple (should_remove, hit_player)
        """
        if not self.active:
            return True, False
        
        speed_multiplier = max(0.0, speed_multiplier)
        self.age += speed_multiplier
        if self.age >= self.lifetime:
            self.active = False
            return True, False
        
        # Move bullet with segmentation to prevent tunneling
        total_distance = self.speed * speed_multiplier
        
        # Determine number of segments based on bullet size/speed
        # We want to check at least every radius to ensure we don't skip over obstacles
        # But for performance, we can be a bit looser, say every 2*radius or fixed step
        step_size = self.radius * 2
        if total_distance <= step_size:
            segments = 1
            segment_distance = total_distance
        else:
            segments = int(math.ceil(total_distance / step_size))
            segment_distance = total_distance / segments
            
        for _ in range(segments):
            # Calculate next position
            new_x = self.center_x + self.velocity_x * (segment_distance / self.speed)
            new_y = self.center_y + self.velocity_y * (segment_distance / self.speed)
            
            # Check screen boundaries
            if (new_x < 0 or new_x > config.SCREEN_WIDTH or 
                new_y < 0 or new_y > config.SCREEN_HEIGHT):
                self.active = False
                return True, False
            
            # Check obstacle collisions
            for obstacle in obstacles:
                closest_x = max(obstacle.left, min(new_x, obstacle.right))
                closest_y = max(obstacle.bottom, min(new_y, obstacle.top))
                
                dist = get_distance(new_x, new_y, closest_x, closest_y)
                if dist < self.radius:
                    self.active = False
                    return True, False
            
            # Check player collision (if player provided)
            if player and player.alive:
                dist_player = get_distance(new_x, new_y, player.center_x, player.center_y)
                if dist_player < (self.radius + player.radius):
                    self.active = False
                    return True, True
            
            # Update position for next segment
            self.center_x = new_x
            self.center_y = new_y
            
        return False, False
    
    def check_hit_player(self, player: 'Player') -> bool:
        """Check if bullet hit the player."""
        if not self.active or not player.alive:
            return False
        
        distance = get_distance(self.center_x, self.center_y,
                               player.center_x, player.center_y)
        return distance < (self.radius + player.radius)
    
    def draw_colored(self):
        """Draw the bullet."""
        if self.active:
            # Draw bullet as a circle with a trail
            arcade.draw_circle_filled(
                self.center_x, self.center_y,
                self.radius,
                self.color
            )
            
            # Draw motion trail
            trail_length = 10
            trail_x = self.center_x - self.velocity_x / self.speed * trail_length
            trail_y = self.center_y - self.velocity_y / self.speed * trail_length
            arcade.draw_line(
                self.center_x, self.center_y,
                trail_x, trail_y,
                (*self.color[:3], 100), 2
            )


class Player(arcade.SpriteSolidColor):
    """
    Player character controlled by user or RL agent.
    """
    
    def __init__(self, x: float, y: float):
        super().__init__(config.PLAYER_SIZE * 2, config.PLAYER_SIZE * 2, config.PLAYER_COLOR)
        self.center_x = x
        self.center_y = y
        self.radius = config.PLAYER_SIZE
        self.speed = config.PLAYER_MOVEMENT_SPEED
        self.alive = True
        self.kills = 0
        
        # Animated sprite for visual representation
        self.animated_sprite = AnimatedPlayerSprite(x, y)
        
        # Attack state
        self.is_attacking = False
        self.attack_target = None
        self.damage_dealt = False  # Track if damage was dealt in current attack
        
        # Movement tracking for animation
        self.last_move_dx = 0
        self.last_move_dy = 0
        
        # Point-and-click movement with pathfinding
        self.target_position = None  # Final destination (x, y) or None
        self.path_waypoints = []  # List of waypoints to follow
        self.current_waypoint_idx = 0  # Index of current waypoint
        self.movement_threshold = 8.0  # Stop when within 8 pixels of waypoint
        
    def set_target(self, target_x: float, target_y: float, obstacles: List[Obstacle], 
                   grid_width: int, grid_height: int, tile_size: int):
        """
        Set target position and calculate path using A* pathfinding.
        
        Args:
            target_x, target_y: Desired destination in world coordinates
            obstacles: List of obstacles to avoid
            grid_width, grid_height: Grid dimensions
            tile_size: Size of each tile
        """
        self.target_position = (target_x, target_y)
        
        # Calculate path using A* with player's radius
        path = find_path(
            self.center_x, self.center_y,
            target_x, target_y,
            obstacles, tile_size,
            grid_width, grid_height,
            self.radius  # Pass player radius for collision checking
        )
        
        if path:
            self.path_waypoints = path
            self.current_waypoint_idx = 0
        else:
            # No path found, clear target
            self.target_position = None
            self.path_waypoints = []
            self.current_waypoint_idx = 0
    
    def clear_target(self):
        """Clear movement target and path."""
        self.target_position = None
        self.path_waypoints = []
        self.current_waypoint_idx = 0
    
    def update_movement(
        self,
        obstacles: List[Obstacle],
        screen_width: float,
        screen_height: float,
        speed_multiplier: float = 1.0,
    ):
        """
        Update pathfinding-based movement toward target.
        Follows waypoints from A* pathfinding algorithm.
        Called each frame to move player along calculated path.
        """
        if not self.alive or not self.path_waypoints or self.is_attacking:
            # Update animation even if not moving
            if not self.is_attacking:
                self.animated_sprite.update_animation(0, 0)
            return
        
        # Get current waypoint
        if self.current_waypoint_idx >= len(self.path_waypoints):
            # Reached end of path
            self.clear_target()
            self.animated_sprite.update_animation(0, 0)
            return
        
        waypoint_x, waypoint_y = self.path_waypoints[self.current_waypoint_idx]
        
        # Calculate distance to current waypoint
        distance = get_distance(self.center_x, self.center_y, waypoint_x, waypoint_y)
        
        # If close enough to waypoint, move to next one
        if distance < self.movement_threshold:
            self.current_waypoint_idx += 1
            if self.current_waypoint_idx >= len(self.path_waypoints):
                # Reached final destination
                self.clear_target()
                self.animated_sprite.update_animation(0, 0)
                return
            waypoint_x, waypoint_y = self.path_waypoints[self.current_waypoint_idx]
            distance = get_distance(self.center_x, self.center_y, waypoint_x, waypoint_y)
        
        # Calculate direction vector toward waypoint
        dx = waypoint_x - self.center_x
        dy = waypoint_y - self.center_y
        
        # Normalize and scale by speed (with multiplier)
        magnitude = math.sqrt(dx * dx + dy * dy)
        norm_dx = 0
        norm_dy = 0
        if magnitude > 0:
            norm_dx = dx / magnitude
            norm_dy = dy / magnitude
            dx = norm_dx * self.speed * speed_multiplier
            dy = norm_dy * self.speed * speed_multiplier
        
        # Calculate new position
        new_x = self.center_x + dx
        new_y = self.center_y + dy
        
        # Check screen boundaries
        new_x = max(self.radius, min(screen_width - self.radius, new_x))
        new_y = max(self.radius, min(screen_height - self.radius, new_y))
        
        # Check obstacle collisions
        collision = False
        for obstacle in obstacles:
            closest_x = max(obstacle.left, min(new_x, obstacle.right))
            closest_y = max(obstacle.bottom, min(new_y, obstacle.top))
            
            dist = get_distance(new_x, new_y, closest_x, closest_y)
            if dist < self.radius + 2:  # Small buffer
                collision = True
                break
        
        if not collision:
            # Move to new position
            self.center_x = new_x
            self.center_y = new_y
            # Update animated sprite
            self.animated_sprite.center_x = new_x
            self.animated_sprite.center_y = new_y
            # Update animation with normalized direction
            self.animated_sprite.update_animation(norm_dx, norm_dy)
        else:
            # Path is blocked, try to recalculate
            # For now, just clear target (player can click again)
            self.clear_target()
            self.animated_sprite.update_animation(0, 0)

    def move(
        self,
        dx: float,
        dy: float,
        obstacles: List[Obstacle],
        screen_width: float,
        screen_height: float,
        step_scale: float = 1.0,
    ) -> bool:
        """Discrete tile movement with optional speed scaling."""
        if not self.alive or self.is_attacking:
            return False

        if dx == 0 and dy == 0:
            return False

        step_scale = max(0.0, step_scale)
        # FIX: Use player speed instead of TILE_SIZE for movement distance
        # This ensures player moves at the same speed as enemies (approx 2.5 px/frame)
        # instead of jumping one whole tile (56 px) per step
        total_distance = self.speed * step_scale
        if total_distance <= 0:
            return False

        # For small movements, we might not need multiple segments
        # But for safety with collision, we ensure at least one check per tile size roughly
        # FIX: Use smaller step size (e.g. 4px) to allow partial movement near walls
        # This prevents the agent from getting stuck if a 25px move is blocked by a wall 20px away
        step_size = 4.0
        segments = max(1, int(math.ceil(total_distance / step_size)))
        segment_distance = total_distance / segments

        moved = False
        for _ in range(segments):
            target_x = self.center_x + dx * segment_distance
            target_y = self.center_y + dy * segment_distance

            # Clamp to screen bounds
            target_x = max(self.radius, min(screen_width - self.radius, target_x))
            target_y = max(self.radius, min(screen_height - self.radius, target_y))

            # Collision check per segment
            blocked = False
            for obstacle in obstacles:
                closest_x = max(obstacle.left, min(target_x, obstacle.right))
                closest_y = max(obstacle.bottom, min(target_y, obstacle.top))
                if get_distance(target_x, target_y, closest_x, closest_y) < self.radius:
                    blocked = True
                    break

            if blocked:
                break

            self.center_x = target_x
            self.center_y = target_y
            moved = True

        if moved:
            self.animated_sprite.center_x = self.center_x
            self.animated_sprite.center_y = self.center_y
            self.animated_sprite.update_animation(dx, dy)

        return moved

    def can_attack(self, enemy: 'Enemy') -> bool:
        """Check if player is close enough to attack enemy."""
        if not self.alive or not enemy.alive or self.is_attacking:
            return False
        distance = get_distance(self.center_x, self.center_y, 
                               enemy.center_x, enemy.center_y)
        attack_range = getattr(config, 'PLAYER_MELEE_RANGE', getattr(config, 'PLAYER_ATTACK_RANGE', 30))
        return distance < attack_range
    
    def start_attack(self, enemy: 'Enemy'):
        """
        Start an attack animation against an enemy.
        
        Args:
            enemy: The enemy being attacked
        """
        if not self.alive or not enemy.alive or self.is_attacking:
            return
        
        self.is_attacking = True
        self.attack_target = enemy
        self.damage_dealt = False
        
        # Start the attack animation on the sprite
        self.animated_sprite.start_attack_animation(enemy)
    
    def update_attack(self) -> bool:
        """
        Update attack state. Called each frame.
        
        Returns:
            True if damage should be dealt this frame, False otherwise
        """
        if not self.is_attacking:
            return False
        
        # Update the attack animation frames
        self.animated_sprite.update_animation(0, 0)
        
        # Check if we should deal damage
        if not self.damage_dealt and self.animated_sprite.should_deal_damage():
            self.damage_dealt = True
            return True
        
        # Check if attack animation is complete
        if not self.animated_sprite.is_attacking():
            self.is_attacking = False
            self.attack_target = None
            self.damage_dealt = False
        
        return False
    
    def die(self):
        """Kill the player."""
        self.alive = False
        self.color = (100, 100, 100)  # Gray when dead
    
    def draw_colored(self):
        """Draw the player using animated sprite."""
        if self.alive:
            # Draw the animated sprite using arcade's texture drawing
            if self.animated_sprite.texture:
                # Use the sprite's width and height properties (which include scale)
                width = self.animated_sprite.width
                height = self.animated_sprite.height
                half_width = width / 2
                half_height = height / 2
                
                # Create a Rect for the sprite position
                rect = arcade.LRBT(
                    left=self.animated_sprite.center_x - half_width,
                    right=self.animated_sprite.center_x + half_width,
                    bottom=self.animated_sprite.center_y - half_height,
                    top=self.animated_sprite.center_y + half_height
                )
                
                # Draw the texture
                arcade.draw_texture_rect(
                    texture=self.animated_sprite.texture,
                    rect=rect,
                    angle=self.animated_sprite.angle
                )
        else:
            # Draw gray circle when dead
            arcade.draw_circle_filled(
                self.center_x, self.center_y,
                self.radius,
                (100, 100, 100)
            )


class Enemy(arcade.SpriteSolidColor):
    """
    Enemy AI with patrol and chase behavior, using ray casting for vision.
    """
    
    def __init__(self, x: float, y: float):
        # Use GUARD config if available, fall back to ENEMY for compatibility
        size = getattr(config, 'GUARD_SIZE', getattr(config, 'ENEMY_SIZE', 20))
        color = getattr(config, 'GUARD_COLOR', getattr(config, 'ENEMY_COLOR', (255, 50, 50)))
        
        super().__init__(size * 2, size * 2, color)
        self.center_x = x
        self.center_y = y
        self.radius = size
        self.speed = getattr(config, 'GUARD_MOVEMENT_SPEED', getattr(config, 'ENEMY_MOVEMENT_SPEED', 1.0))
        self.chase_speed = getattr(config, 'GUARD_CHASE_SPEED', getattr(config, 'ENEMY_CHASE_SPEED', 1.5))
        self.alive = True
        
        # Vision properties
        self.vision_range = getattr(config, 'GUARD_VISION_RANGE', getattr(config, 'ENEMY_VISION_RANGE', 200))
        self.vision_angle = 0  # Direction enemy is facing
        self.fov = getattr(config, 'GUARD_VISION_ANGLE', getattr(config, 'ENEMY_VISION_ANGLE', 60))
        self.can_see_player = False
        
        # AI state
        self.state = "patrol"  # patrol, chase, alert
        self.current_patrol_index = 0
        self.patrol_pause_counter = 0
        self.last_known_player_pos = None
        
        # Alert state
        self.alert_timer = 0
        self.alert_duration = 180  # Base frames to stay alert (will be scaled by speed_multiplier)
        
        # Shooting
        self.shoot_cooldown = 0
        self.shoot_delay_timer = 0  # Delay before shooting when first seeing player
        self.is_shooting = False
        
        # Pathfinding (like player)
        self.target_position = None  # Current navigation target
        self.path_waypoints = []  # Waypoints from A* pathfinding
        self.current_waypoint_idx = 0
        self.movement_threshold = 8.0  # Distance to consider waypoint reached
        self.path_recalc_timer = 0  # Timer to avoid recalculating path every frame
        
    def update_ai(self, player: Player, obstacles: List[Obstacle], delta_time: float = 1.0,
                  grid_width: int = 16, grid_height: int = 16, tile_size: int = 50) -> Optional[Bullet]:
        """
        Update enemy AI behavior.
        
        Args:
            player: Player entity
            obstacles: List of obstacles
            delta_time: Time multiplier for speed
            grid_width, grid_height: Grid dimensions for pathfinding
            tile_size: Tile size for pathfinding
        
        Returns:
            Bullet object if enemy shoots, None otherwise
        """
        if not self.alive:
            return None
        
        # Update cooldowns
        if self.shoot_cooldown > 0:
            self.shoot_cooldown = max(0.0, self.shoot_cooldown - delta_time)
        
        # Check if can see player
        self.can_see_player = self._check_player_vision(player, obstacles)
        
        bullet = None
        if self.can_see_player:
            self.state = "chase"
            self.last_known_player_pos = (player.center_x, player.center_y)
            # Scale alert duration inversely with speed_multiplier to maintain same real-time duration
            self.alert_timer = self.alert_duration / max(0.1, delta_time)
            self.color = getattr(config, 'GUARD_ALERT_COLOR', getattr(config, 'ENEMY_ALERT_COLOR', (255, 150, 0)))
            
            # Handle shooting
            # Scale delay and cooldown inversely with speed_multiplier to maintain same real-time duration
            base_delay = float(getattr(config, 'ENEMY_SHOOT_DELAY', 30))
            delay = base_delay / max(0.1, delta_time)  # At 2x speed, 30 frames becomes 15 frames (same real time)
            if self.shoot_delay_timer < delay:
                self.shoot_delay_timer = min(delay, self.shoot_delay_timer + delta_time)
            elif self.shoot_cooldown <= 0:
                # Shoot at player
                bullet = self._shoot_at_player(player, delta_time)
                base_cooldown = float(getattr(config, 'ENEMY_SHOOT_COOLDOWN', 60))
                cooldown = base_cooldown / max(0.1, delta_time)  # At 2x speed, 60 frames becomes 30 frames (same real time)
                self.shoot_cooldown = cooldown
                self.is_shooting = True
        else:
            # Reset shoot delay when losing sight of player
            self.shoot_delay_timer = 0.0
            self.is_shooting = False
            
            if self.alert_timer > 0:
                self.state = "alert"
                self.alert_timer = max(0.0, self.alert_timer - delta_time)
                self.color = getattr(config, 'GUARD_ALERT_COLOR', getattr(config, 'ENEMY_ALERT_COLOR', (255, 150, 0)))
            else:
                self.state = "patrol"
                color = getattr(config, 'GUARD_COLOR', getattr(config, 'ENEMY_COLOR', (255, 50, 50)))
                self.color = color
        
        # Update path recalc timer
        if self.path_recalc_timer > 0:
            self.path_recalc_timer = max(0.0, self.path_recalc_timer - delta_time)
        
        # Execute behavior based on state
        if self.state == "chase":
            self._chase_player(player, obstacles, delta_time, grid_width, grid_height, tile_size)
        elif self.state == "alert" and self.last_known_player_pos:
            self._investigate_position(self.last_known_player_pos, obstacles, delta_time, 
                                      grid_width, grid_height, tile_size)
        else:
            self._patrol(obstacles, delta_time, grid_width, grid_height, tile_size)
        
        return bullet
    
    def _check_player_vision(self, player: Player, obstacles: List[Obstacle]) -> bool:
        """Check if enemy can see the player using ray casting."""
        if not player.alive:
            return False
        
        # Check if player is in vision cone
        in_cone = is_point_in_cone(
            player.center_x, player.center_y,
            self.center_x, self.center_y,
            self.vision_angle, self.fov, self.vision_range
        )
        
        if not in_cone:
            return False
        
        # Check line of sight (not blocked by obstacles)
        return has_line_of_sight(self.center_x, self.center_y,
                                player.center_x, player.center_y,
                                obstacles)
    
    def _shoot_at_player(self, player: Player, speed_multiplier: float = 1.0) -> Bullet:
        """
        Create a bullet aimed at the player.
        
        Args:
            player: Target player
            speed_multiplier: Current speed multiplier for scaling bullet lifetime
        
        Returns:
            Bullet object
        """
        # Calculate angle to player
        angle = get_angle_to_point(self.center_x, self.center_y,
                                   player.center_x, player.center_y)
        
        # Create bullet at enemy position with speed_multiplier for lifetime scaling
        bullet = Bullet(self.center_x, self.center_y, angle, id(self), speed_multiplier)
        return bullet
    
    def _set_pathfinding_target(self, target_x: float, target_y: float, obstacles: List[Obstacle],
                                grid_width: int, grid_height: int, tile_size: int):
        """
        Calculate A* path to target position.
        
        Args:
            target_x, target_y: Destination coordinates
            obstacles: List of obstacles to avoid
            grid_width, grid_height: Grid dimensions
            tile_size: Size of each tile
        """
        self.target_position = (target_x, target_y)
        
        # Calculate path using A*
        path = find_path(
            self.center_x, self.center_y,
            target_x, target_y,
            obstacles, tile_size,
            grid_width, grid_height,
            self.radius  # Enemy's radius for collision checking
        )
        
        if path:
            self.path_waypoints = path
            self.current_waypoint_idx = 0
        else:
            # No path found, clear everything
            self.target_position = None
            self.path_waypoints = []
            self.current_waypoint_idx = 0
    
    def _clear_path(self):
        """Clear current pathfinding target and waypoints."""
        self.target_position = None
        self.path_waypoints = []
        self.current_waypoint_idx = 0
    
    def _follow_path(self, speed_multiplier: float = 1.0) -> bool:
        """
        Follow current pathfinding waypoints.
        
        Args:
            speed_multiplier: Multiplier for movement speed
        
        Returns:
            True if reached destination, False if still moving
        """
        if not self.path_waypoints:
            return True
        
        # Get current waypoint
        if self.current_waypoint_idx >= len(self.path_waypoints):
            self._clear_path()
            return True
        
        waypoint_x, waypoint_y = self.path_waypoints[self.current_waypoint_idx]
        
        # Calculate distance to current waypoint
        distance = get_distance(self.center_x, self.center_y, waypoint_x, waypoint_y)
        
        # If close enough to waypoint, move to next one
        if distance < self.movement_threshold:
            self.current_waypoint_idx += 1
            if self.current_waypoint_idx >= len(self.path_waypoints):
                self._clear_path()
                return True
            waypoint_x, waypoint_y = self.path_waypoints[self.current_waypoint_idx]
        
        # Calculate angle to waypoint and update vision direction
        angle = get_angle_to_point(self.center_x, self.center_y, waypoint_x, waypoint_y)
        self.vision_angle = angle
        
        # Move toward waypoint
        angle_rad = math.radians(angle)
        move_speed = self.speed * speed_multiplier
        
        # Check if we would overshoot the waypoint
        if move_speed >= distance:
            # We reached the waypoint and have extra movement
            self.center_x = waypoint_x
            self.center_y = waypoint_y
            
            remaining_movement = move_speed - distance
            self.current_waypoint_idx += 1
            
            # If there are more waypoints, use remaining movement
            if self.current_waypoint_idx < len(self.path_waypoints):
                # Recursive call with remaining movement converted to multiplier
                # remaining_movement = speed * remaining_multiplier
                # remaining_multiplier = remaining_movement / speed
                if self.speed > 0:
                    remaining_multiplier = remaining_movement / self.speed
                    return self._follow_path(remaining_multiplier)
            else:
                self._clear_path()
                return True
        else:
            # Normal movement
            dx = math.cos(angle_rad) * move_speed
            dy = math.sin(angle_rad) * move_speed
            
            # Direct movement (pathfinding already avoids obstacles)
            self.center_x += dx
            self.center_y += dy
        
        return False
    
    def _chase_player(self, player: Player, obstacles: List[Obstacle], delta_time: float,
                     grid_width: int, grid_height: int, tile_size: int):
        """Chase the player using pathfinding."""
        # Recalculate path periodically or when target changed significantly
        should_recalc = False
        if self.path_recalc_timer <= 0:
            should_recalc = True
            # Scale recalc timer by speed - at 1x speed, recalc every 30 frames (0.5s at 60fps)
            # At 2x speed, we want same real-time interval, so use 30/delta_time
            base_recalc_interval = 30.0
            self.path_recalc_timer = base_recalc_interval / max(0.1, delta_time)
        
        # Also recalculate if target moved significantly
        if self.target_position:
            dist_to_old_target = get_distance(player.center_x, player.center_y,
                                              self.target_position[0], self.target_position[1])
            if dist_to_old_target > 30:  # Player moved more than 30 pixels
                should_recalc = True
        else:
            should_recalc = True
        
        if should_recalc:
            self._set_pathfinding_target(player.center_x, player.center_y, obstacles,
                                        grid_width, grid_height, tile_size)
        
        # Follow the path
        # FIX: Calculate multiplier relative to base speed
        # chase_speed is absolute speed (e.g. 2.5), speed is base speed (e.g. 2.0)
        # We want final speed to be chase_speed
        if self.speed > 0:
            chase_multiplier = self.chase_speed / self.speed
        else:
            chase_multiplier = 1.0
            
        self._follow_path(chase_multiplier * delta_time)
    
    def _investigate_position(self, position: Tuple[float, float], 
                            obstacles: List[Obstacle], delta_time: float,
                            grid_width: int, grid_height: int, tile_size: int):
        """Move to last known player position using pathfinding."""
        target_x, target_y = position
        distance = get_distance(self.center_x, self.center_y, target_x, target_y)
        
        if distance < 10:  # Reached position
            self.last_known_player_pos = None
            self.alert_timer = 0
            self._clear_path()
            return
        
        # Set path to investigation position if not already set
        if not self.target_position or get_distance(target_x, target_y, 
                                                    self.target_position[0], 
                                                    self.target_position[1]) > 5:
            self._set_pathfinding_target(target_x, target_y, obstacles,
                                        grid_width, grid_height, tile_size)
        
        # Follow the path
        reached = self._follow_path(self.speed * delta_time)
        if reached:
            self.last_known_player_pos = None
            self.alert_timer = 0

    def _patrol(self, obstacles: List[Obstacle], delta_time: float,
                grid_width: int, grid_height: int, tile_size: int):

        # Handle pause state
        if self.patrol_pause_counter > 0:
            self.patrol_pause_counter = max(0.0, self.patrol_pause_counter - delta_time)
            if self.patrol_pause_counter > 0:
                return

        # If we're currently moving to a tile, continue moving
        if self.target_position:
            reached = self._follow_path(self.speed * delta_time)
            if reached:
                # Reached the tile, pause before choosing next move
                # Scale pause inversely with speed_multiplier to maintain same real-time duration
                base_pause = float(random.randint(5, config.GUARD_PATROL_PAUSE_TIME))
                self.patrol_pause_counter = base_pause / max(0.1, delta_time)
                self._clear_path()
            return

        # If no target, pick a random adjacent tile to move to
        # Get current tile position
        current_tile_x = int(self.center_x / tile_size)
        current_tile_y = int(self.center_y / tile_size)

        # Possible moves: up, down, left, right
        possible_moves = [
            (0, 1),  # Up
            (0, -1),  # Down
            (1, 0),  # Right
            (-1, 0),  # Left
        ]

        # Shuffle moves for randomness
        random.shuffle(possible_moves)

        # Try each direction until we find a valid tile
        for dx, dy in possible_moves:
            target_tile_x = current_tile_x + dx
            target_tile_y = current_tile_y + dy

            # Check bounds
            if (target_tile_x < 0 or target_tile_x >= grid_width or
                    target_tile_y < 0 or target_tile_y >= grid_height):
                continue

            # Convert tile to world coordinates (center of tile)
            target_x = target_tile_x * tile_size + tile_size / 2
            target_y = target_tile_y * tile_size + tile_size / 2

            # Check if tile is blocked by obstacle
            tile_blocked = False
            for obstacle in obstacles:
                if (obstacle.left <= target_x <= obstacle.right and
                        obstacle.bottom <= target_y <= obstacle.top):
                    tile_blocked = True
                    break

            if not tile_blocked:
                # Valid tile found, set it as target
                self._set_pathfinding_target(target_x, target_y, obstacles,
                                             grid_width, grid_height, tile_size)

                # Update vision angle to face the direction we're moving
                angle = get_angle_to_point(self.center_x, self.center_y, target_x, target_y)
                self.vision_angle = angle
                break

        # If no valid moves found (stuck), just pause
        if not self.target_position:
            # Scale pause inversely with speed_multiplier to maintain same real-time duration
            base_pause = float(random.randint(30, 60))
            self.patrol_pause_counter = base_pause / max(0.1, delta_time)

    def _move_with_collision(self, dx: float, dy: float, obstacles: List[Obstacle]) -> bool:
        """Move with obstacle collision detection."""
        # Add a small buffer to prevent clipping into walls
        buffer = 2.0
        
        new_x = self.center_x + dx
        new_y = self.center_y + dy
        
        # Check boundaries with buffer
        new_x = max(self.radius + buffer, min(config.SCREEN_WIDTH - self.radius - buffer, new_x))
        new_y = max(self.radius + buffer, min(config.SCREEN_HEIGHT - self.radius - buffer, new_y))
        
        # Check obstacle collisions with expanded collision radius
        collision = False
        collision_radius = self.radius + buffer
        
        for obstacle in obstacles:
            # Calculate closest point on rectangle to circle
            closest_x = max(obstacle.left, min(new_x, obstacle.right))
            closest_y = max(obstacle.bottom, min(new_y, obstacle.top))
            
            # Calculate distance from center of enemy to closest point
            dist = get_distance(new_x, new_y, closest_x, closest_y)
            
            if dist < collision_radius:
                collision = True
                break
        
        if not collision:
            self.center_x = new_x
            self.center_y = new_y
            return True
        else:
            # If collision, try sliding along the wall
            # Try moving only in x direction
            test_x = self.center_x + dx
            test_x = max(self.radius + buffer, min(config.SCREEN_WIDTH - self.radius - buffer, test_x))
            
            x_collision = False
            for obstacle in obstacles:
                closest_x = max(obstacle.left, min(test_x, obstacle.right))
                closest_y = max(obstacle.bottom, min(self.center_y, obstacle.top))
                dist = get_distance(test_x, self.center_y, closest_x, closest_y)
                if dist < collision_radius:
                    x_collision = True
                    break
            
            if not x_collision:
                self.center_x = test_x
                return True
            
            # Try moving only in y direction
            test_y = self.center_y + dy
            test_y = max(self.radius + buffer, min(config.SCREEN_HEIGHT - self.radius - buffer, test_y))
            
            y_collision = False
            for obstacle in obstacles:
                closest_x = max(obstacle.left, min(self.center_x, obstacle.right))
                closest_y = max(obstacle.bottom, min(test_y, obstacle.top))
                dist = get_distance(self.center_x, test_y, closest_x, closest_y)
                if dist < collision_radius:
                    y_collision = True
                    break
            
            if not y_collision:
                self.center_y = test_y
                return True
            
            # If both failed, rotate vision angle
            self.vision_angle = (self.vision_angle + random.uniform(45, 135)) % 360
        
        return False
    
    def die(self):
        """Kill the enemy."""
        self.alive = False
        self.color = (50, 50, 50)  # Dark gray when dead
    
    def check_collision_with_player(self, player: Player) -> bool:
        """
        Check if enemy caught the player (deprecated - now enemies shoot).
        Kept for backward compatibility but not used for death.
        """
        if not self.alive or not player.alive:
            return False
        return check_collision_circles(
            self.center_x, self.center_y, self.radius,
            player.center_x, player.center_y, player.radius
        )
    
    def draw_colored(self):
        """Draw the enemy as a colored circle."""
        if self.alive:
            arcade.draw_circle_filled(
                self.center_x, self.center_y,
                self.radius,
                self.color
            )
            
            # Draw muzzle flash when shooting
            cooldown = getattr(config, 'ENEMY_SHOOT_COOLDOWN', 60)
            if self.is_shooting and self.shoot_cooldown > cooldown - 5:
                # Flash at the front of the enemy
                angle_rad = math.radians(self.vision_angle)
                flash_distance = self.radius + 5
                flash_x = self.center_x + math.cos(angle_rad) * flash_distance
                flash_y = self.center_y + math.sin(angle_rad) * flash_distance
                
                # Draw bright flash
                arcade.draw_circle_filled(flash_x, flash_y, 8, (255, 255, 200))
                arcade.draw_circle_filled(flash_x, flash_y, 5, (255, 255, 100))
