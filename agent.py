"""
Simple Q-Learning Agent for Hunter Assassin Game
Clean and easy to understand implementation
"""

import numpy as np
import random
import pickle
import time
from pathlib import Path
from typing import Tuple, Dict, Optional, Union

import config


class SimpleAgent:
    """
    Simple Q-Learning agent with discrete state space.
    
    The agent:
    - Converts continuous observations to discrete grid positions
    - Uses Q-table to learn optimal actions
    - Employs epsilon-greedy exploration strategy
    """
    
    def __init__(
        self,
        grid_size: int = 16,
        model_path: Optional[Union[str, Path]] = None,
        auto_save: bool = False,
    ):
        """
        Initialize the Q-learning agent.
        
        Args:
            grid_size: Size of the grid for discretizing position (16x16 by default)
            model_path: Optional path to load/save learned parameters
            auto_save: Automatically persist the model after each episode
        """
        # Q-table: stores Q-values for each (state, action) pair
        # State: (grid_x, grid_y, enemy_quadrant)
        self.q_table: Dict[Tuple[int, int, int], list] = {}
        self.grid_size = grid_size
        self.model_path = Path(model_path).expanduser() if model_path else None
        self.auto_save = auto_save
        if self.auto_save and self.model_path is None:
            raise ValueError("auto_save=True requires a valid model_path")
        
        # Learning parameters
        self.learning_rate = 0.1      # How fast to learn (alpha)
        self.discount_factor = 0.95    # Future reward importance (gamma)
        self.epsilon = 1.0             # Exploration rate (start with 100% exploration)
        self.epsilon_min = 0.01        # Minimum exploration rate
        self.epsilon_decay = 0.995     # Decay rate per episode
        
        # Statistics
        self.episodes_trained = 0
        self.total_reward = 0
        
        self._loaded_from_disk = False
        if self.model_path and self.model_path.exists():
            self.load(self.model_path)
            self._loaded_from_disk = True
        
        if self._loaded_from_disk:
            print(f"✓ Agent loaded from '{self.model_path}' (grid: {grid_size}x{grid_size})")
        else:
            print(f"✓ Agent initialized (grid: {grid_size}x{grid_size})")
    
    def discretize_observation(self, observation: np.ndarray) -> Tuple[int, int]:
        """
        Convert continuous observation to discrete state (grid position).
        
        Args:
            observation: Raw observation from environment
            
        Returns:
            Tuple of (grid_x, grid_y) representing discretized position
        """
        # Observation structure:
        # [0:16]   = ray distances
        # [16]     = player x (normalized 0-1)
        # [17]     = player y (normalized 0-1)
        # [18]     = player alive
        # [19:27]  = bullet info
        # [28+]    = enemy info
        
        num_rays = 16
        player_x_norm = observation[num_rays]      # Position X (0-1)
        player_y_norm = observation[num_rays + 1]  # Position Y (0-1)
        
        # Convert to grid coordinates
        grid_x = int(player_x_norm * self.grid_size)
        grid_y = int(player_y_norm * self.grid_size)
        
        # Clamp to valid range
        grid_x = max(0, min(self.grid_size - 1, grid_x))
        grid_y = max(0, min(self.grid_size - 1, grid_y))
        
        # Parse enemy information to find nearest enemy direction
        # Enemy info starts at index 28 (16 rays + 3 player + 9 bullet)
        # Each enemy has 8 values
        enemy_start_idx = 28
        enemy_data_size = 8
        num_enemies = (len(observation) - enemy_start_idx) // enemy_data_size
        
        nearest_enemy_quadrant = 0 # 0 = No enemy
        min_dist = float('inf')
        
        for i in range(num_enemies):
            base_idx = enemy_start_idx + (i * enemy_data_size)
            # Check if enemy is alive (index 3 in enemy block)
            is_alive = observation[base_idx + 3] > 0.5
            
            if is_alive:
                rel_x = observation[base_idx]     # Relative X
                rel_y = observation[base_idx + 1] # Relative Y
                dist = observation[base_idx + 2]  # Normalized distance
                
                if dist < min_dist:
                    min_dist = dist
                    # Determine quadrant
                    # 1: Top-Right (+, +)
                    # 2: Top-Left (-, +)
                    # 3: Bottom-Left (-, -)
                    # 4: Bottom-Right (+, -)
                    if rel_x >= 0 and rel_y >= 0:
                        nearest_enemy_quadrant = 1
                    elif rel_x < 0 and rel_y >= 0:
                        nearest_enemy_quadrant = 2
                    elif rel_x < 0 and rel_y < 0:
                        nearest_enemy_quadrant = 3
                    else: # rel_x >= 0 and rel_y < 0
                        nearest_enemy_quadrant = 4
        
        return (grid_x, grid_y, nearest_enemy_quadrant)
    
    def choose_action(self, observation: np.ndarray) -> int:
        """
        Choose action using epsilon-greedy strategy.
        
        Args:
            observation: Current state observation
            
        Returns:
            Action index (1-4 for up/down/left/right)
        """
        state = self.discretize_observation(observation)
        
        # Epsilon-greedy: explore vs exploit
        if random.random() < self.epsilon:
            # Explore: random action
            return random.randint(1, 4)
        else:
            # Exploit: best known action
            if state in self.q_table:
                # Choose action with highest Q-value
                q_values = self.q_table[state]
                return int(np.argmax(q_values)) + 1  # +1 because actions are 1-4
            else:
                # Never seen this state, choose randomly
                return random.randint(1, 4)
    
    def learn(self, observation: np.ndarray, action: int, reward: float, 
              next_observation: np.ndarray, done: bool):
        """
        Update Q-values based on experience.
        
        Args:
            observation: Current state
            action: Action taken
            reward: Reward received
            next_observation: Next state
            done: Whether episode ended
        """
        state = self.discretize_observation(observation)
        next_state = self.discretize_observation(next_observation)
        
        # Initialize Q-values for new states
        if state not in self.q_table:
            self.q_table[state] = [0.0, 0.0, 0.0, 0.0]
        if next_state not in self.q_table:
            self.q_table[next_state] = [0.0, 0.0, 0.0, 0.0]
        
        # Q-learning update formula
        action_idx = action - 1  # Convert action 1-4 to index 0-3
        current_q = self.q_table[state][action_idx]
        
        if done:
            # No future rewards if episode ended
            max_next_q = 0.0
        else:
            # Best possible future reward
            max_next_q = max(self.q_table[next_state])
        
        # Update Q-value: Q(s,a) = Q(s,a) + α[r + γ*max(Q(s',a')) - Q(s,a)]
        new_q = current_q + self.learning_rate * (
            reward + self.discount_factor * max_next_q - current_q
        )
        self.q_table[state][action_idx] = new_q
        
        self.total_reward += reward
    
    def end_episode(self):
        """
        Called at the end of each episode.
        Decays exploration rate.
        """
        self.episodes_trained += 1
        self.epsilon = max(self.epsilon_min, self.epsilon * self.epsilon_decay)
        
        if self.auto_save and self.model_path:
            self.save(silent=True)
    
    def get_stats(self) -> Dict:
        """Get training statistics."""
        return {
            'episodes': self.episodes_trained,
            'q_table_size': len(self.q_table),
            'epsilon': self.epsilon,
            'total_reward': self.total_reward
        }
    
    def print_stats(self):
        """Print current statistics."""
        stats = self.get_stats()
        print("\n" + "=" * 60)
        print("AGENT STATISTICS")
        print("=" * 60)
        print(f"Episodes trained: {stats['episodes']}")
        print(f"Q-table size: {stats['q_table_size']} states")
        print(f"Exploration rate (ε): {stats['epsilon']:.4f}")
        print(f"Total reward: {stats['total_reward']:.1f}")
        print("=" * 60 + "\n")
    
    def save(self, path: Optional[Union[str, Path]] = None, silent: bool = False):
        """
        Persist the agent state to disk.
        
        Args:
            path: Optional path override. Defaults to the configured model_path.
            silent: Suppress success output (useful for frequent auto-saves)
        """
        target = Path(path).expanduser() if path else self.model_path
        if target is None:
            raise ValueError("No model path provided for saving.")
        
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "grid_size": self.grid_size,
            "q_table": self.q_table,
            "learning_rate": self.learning_rate,
            "discount_factor": self.discount_factor,
            "epsilon": self.epsilon,
            "epsilon_min": self.epsilon_min,
            "epsilon_decay": self.epsilon_decay,
            "episodes_trained": self.episodes_trained,
            "total_reward": self.total_reward,
        }
        
        with target.open("wb") as handle:
            pickle.dump(payload, handle)
        
        if not silent:
            print(f"✓ Agent saved to '{target}'")
    
    def load(self, path: Optional[Union[str, Path]] = None):
        """
        Load the agent state from disk.
        
        Args:
            path: Optional path override. Defaults to the configured model_path.
        """
        source = Path(path).expanduser() if path else self.model_path
        if source is None or not source.exists():
            raise FileNotFoundError(f"Model file '{source}' does not exist.")
        
        with source.open("rb") as handle:
            payload = pickle.load(handle)
        
        self.grid_size = payload.get("grid_size", self.grid_size)
        self.q_table = payload.get("q_table", self.q_table)
        self.learning_rate = payload.get("learning_rate", self.learning_rate)
        self.discount_factor = payload.get("discount_factor", self.discount_factor)
        self.epsilon = payload.get("epsilon", self.epsilon)
        self.epsilon_min = payload.get("epsilon_min", self.epsilon_min)
        self.epsilon_decay = payload.get("epsilon_decay", self.epsilon_decay)
        self.episodes_trained = payload.get("episodes_trained", self.episodes_trained)
        self.total_reward = payload.get("total_reward", self.total_reward)
        
        if self.model_path is None:
            self.model_path = source
        
        print(f"✓ Agent state loaded from '{source}'")


def train_agent(
    num_episodes: int = 100,
    render: bool = False,
    model_path: Optional[Union[str, Path]] = "trained_agent.pkl",
    auto_save: bool = False,
    speed_multiplier: Optional[float] = None,
    random_enemy_spawn: bool = False,
):
    """
    Train the agent in the game environment.
    
    Args:
        num_episodes: Number of episodes to train
        render: Whether to show the game window
        model_path: Path to persist the learned agent parameters
        auto_save: Save the agent automatically after each episode
    """
    from game_env import HunterAssassinEnv
    
    print("\n" + "=" * 60)
    print("TRAINING AGENT")
    print("=" * 60)
    print(f"Episodes: {num_episodes}")
    print(f"Render: {'Yes' if render else 'No (faster training)'}")
    if model_path:
        print(f"Model path: {Path(model_path).expanduser()}")
        print(f"Auto-save: {'Yes' if auto_save else 'No (save at end)'}")
    effective_speed = 1.0 if render else (speed_multiplier if speed_multiplier is not None else config.GAME_SPEED)
    print(f"Speed multiplier: {effective_speed:.2f}x")
    print("=" * 60 + "\n")
    
    # Create environment and agent
    env = HunterAssassinEnv(render_mode=render, speed_multiplier=effective_speed, random_enemy_spawn=random_enemy_spawn)
    if render:
        env.dispatch_events()
        env.on_draw()
        env.flip()
        time.sleep(1.0 / 60.0)
        time.sleep(1.0 / 60.0)
    agent = SimpleAgent(grid_size=16, model_path=model_path, auto_save=auto_save)
    
    # Training statistics
    episode_rewards = []
    episode_kills = []
    wins = 0
    
    # Frame rate limiting for rendering (60fps = 1/60 seconds per frame)
    target_fps = 60.0
    frame_time = 1.0 / target_fps
    last_frame_time = time.time() if render else None
    
    try:
        for episode in range(num_episodes):
            # Reset environment
            observation = env.reset()
            done = False
            episode_reward = 0
            steps = 0
            
            while not done:
                # Frame rate limiting when rendering
                if render and last_frame_time is not None:
                    current_time = time.time()
                    elapsed = current_time - last_frame_time
                    if elapsed < frame_time:
                        time.sleep(frame_time - elapsed)
                    last_frame_time = time.time()
                elif render:
                    last_frame_time = time.time()
                
                # Agent chooses action
                action = agent.choose_action(observation)
                
                # Execute action in environment
                next_observation, reward, done, info = env.step(action)
                
                # Agent learns from experience
                agent.learn(observation, action, reward, next_observation, done)
                
                # Update state
                observation = next_observation
                episode_reward += reward
                steps += 1
                
                # Render if enabled
                if render:
                    env.dispatch_events()  # Process window events
                    env.on_draw()
                    env.flip()
            
            # Episode finished
            agent.end_episode()
            episode_rewards.append(episode_reward)
            # Use actual player kills from environment to avoid lag in info dict
            episode_kills.append(env.player.kills if env.player else 0)
            if info.get('win', False):
                wins += 1
            
            # Print progress every 10 episodes
            if (episode + 1) % 10 == 0:
                avg_reward = np.mean(episode_rewards[-10:])
                avg_kills = np.mean(episode_kills[-10:])
                print(f"Episode {episode + 1:3d}/{num_episodes} | "
                      f"Reward: {avg_reward:6.1f} | "
                      f"Kills: {avg_kills:.1f} | "
                      f"Wins: {wins:2d} | "
                      f"ε: {agent.epsilon:.3f} | "
                      f"Q-states: {len(agent.q_table)}")
        
        # Training complete
        print("\n" + "=" * 60)
        print("TRAINING COMPLETE!")
        print("=" * 60)
        print(f"Total episodes: {num_episodes}")
        print(f"Total wins: {wins} ({100*wins/num_episodes:.1f}%)")
        print(f"Avg reward: {np.mean(episode_rewards):.1f}")
        print(f"Best reward: {max(episode_rewards):.1f}")
        print(f"Avg kills: {np.mean(episode_kills):.2f}")
        print(f"Q-table size: {len(agent.q_table)} states")
        if model_path and not auto_save:
            agent.save(model_path)
        print("=" * 60 + "\n")
        
    finally:
        if render:
            env.close()
    
    return agent


def test_agent(
    agent: SimpleAgent = None,
    num_episodes: int = 5,
    model_path: Optional[Union[str, Path]] = "trained_agent.pkl",
    render: bool = True,
    speed_multiplier: Optional[float] = None,
    random_enemy_spawn: bool = False,
):
    """
    Test the agent (with rendering).
    
    Args:
        agent: Trained agent (or None to load from disk / random agent)
        num_episodes: Number of test episodes
        model_path: Optional path to load a persisted agent
        render: Whether to render the environment (GUI)
    """
    from game_env import HunterAssassinEnv
    
    effective_speed = 1.0 if render else (speed_multiplier if speed_multiplier is not None else config.GAME_SPEED)
    
    print("\n" + "=" * 60)
    print("TESTING AGENT")
    print("=" * 60)
    print(f"Render: {'Yes' if render else 'No'} | Speed multiplier: {effective_speed:.2f}x")
    
    if agent is None:
        resolved_path = Path(model_path).expanduser() if model_path else None
        if resolved_path and resolved_path.exists():
            agent = SimpleAgent(model_path=resolved_path)
        else:
            print("⚠ No agent provided - creating untrained agent")
            agent = SimpleAgent(model_path=resolved_path)
    else:
        print(f"✓ Testing agent with {len(agent.q_table)} learned states")
    
    print("=" * 60 + "\n")
    
    # Disable exploration for testing
    original_epsilon = agent.epsilon
    agent.epsilon = 0.0
    
    env = HunterAssassinEnv(render_mode=render, speed_multiplier=effective_speed, random_enemy_spawn=random_enemy_spawn)
    if render:
        env.dispatch_events()
        env.on_draw()
        env.flip()
    
    wins = 0
    total_reward = 0
    
    # Frame rate limiting for rendering (60fps = 1/60 seconds per frame)
    target_fps = 60.0
    frame_time = 1.0 / target_fps
    last_frame_time = time.time() if render else None
    
    try:
        for episode in range(num_episodes):
            observation = env.reset()
            done = False
            episode_reward = 0
            steps = 0
            
            print(f"\nEpisode {episode + 1}/{num_episodes}")
            
            while not done:
                # Frame rate limiting when rendering
                if render and last_frame_time is not None:
                    current_time = time.time()
                    elapsed = current_time - last_frame_time
                    if elapsed < frame_time:
                        time.sleep(frame_time - elapsed)
                    last_frame_time = time.time()
                elif render:
                    last_frame_time = time.time()
                
                action = agent.choose_action(observation)
                if render:
                    env.dispatch_events()  # Process window events
                observation, reward, done, info = env.step(action)
                episode_reward += reward
                steps += 1
                
                if render:
                    env.on_draw()
                    env.flip()
            
            total_reward += episode_reward
            if info.get('win', False):
                wins += 1
                print(f"  ✓ WIN! Reward: {episode_reward:.1f}, Steps: {steps}")
            else:
                print(f"  ✗ Lost. Reward: {episode_reward:.1f}, Steps: {steps}")
        
        # Test results
        print("\n" + "=" * 60)
        print("TEST RESULTS")
        print("=" * 60)
        print(f"Wins: {wins}/{num_episodes} ({100*wins/num_episodes:.0f}%)")
        print(f"Avg reward: {total_reward/num_episodes:.1f}")
        print("=" * 60 + "\n")
        
    finally:
        env.close()
        # Restore epsilon
        agent.epsilon = original_epsilon
