"""
Hunter Assassin Game - Main Entry Point

This is the main entry point for running the Hunter Assassin game.
You can run this for manual play or use game_env.HunterAssassinEnv for RL training.

Usage:
    python main.py              # Run game with rendering
    python main.py --no-render  # Run without rendering (faster for RL)
    python main.py --demo       # Run a quick demo with random actions
"""
import arcade
import argparse
import numpy as np
from pathlib import Path
from typing import Optional, List, Union

from game_env import HunterAssassinEnv
import config
from agent import train_agent, test_agent


def play_game(render: bool = True, random_enemy_spawn: bool = False):
    """
    Run the game in manual play mode.
    
    Args:
        render: If True, render the game window
        random_enemy_spawn: If True, spawn enemies at random positions
    """
    game = HunterAssassinEnv(render_mode=render, random_enemy_spawn=random_enemy_spawn)
    
    if render:
        print("\n" + "="*60)
        print("Hunter Assassin - Manual Play Mode")
        print("="*60)
        print("\nControls:")
        print("  WASD or Arrow Keys - Move")
        print("  SPACE - Toggle vision rays")
        print("  V - Toggle enemy vision cones")
        print("  R - Reset game")
        print("  ESC - Quit")
        print("\nObjective:")
        print("  Eliminate all enemies without being caught!")
        print("  Get close to enemies to attack them.")
        print("  Stay out of enemy vision cones (yellow).")
        print("="*60 + "\n")
        
        arcade.run()
    else:
        print("Running in headless mode (no rendering)")
        # In headless mode, you would typically call step() manually
        # This is useful for RL training loops


def run_demo(num_episodes: int = 3, render: bool = True, random_enemy_spawn: bool = False):
    """
    Run a demo with random actions to showcase the game.

    Args:
        num_episodes: Number of episodes to run
        render: If True, render the game
        random_enemy_spawn: If True, spawn enemies at random positions
    """
    print("\n" + "="*60)
    print("Hunter Assassin - Random Action Demo")
    print("="*60)
    print(f"\nRunning {num_episodes} episodes with random actions...")
    print("This demonstrates the RL interface.\n")

    game = HunterAssassinEnv(render_mode=render, random_enemy_spawn=random_enemy_spawn)

    for episode in range(num_episodes):
        print(f"\n--- Episode {episode + 1}/{num_episodes} ---")
        obs = game.reset()
        print(f"Observation space size: {len(obs)}")
        print(f"Action space size: {config.NUM_ACTIONS}")

        arcade.run()
        done = False
        episode_reward = 0
        steps = 0

        while not done:
            # Random action
            action = np.random.randint(0, config.NUM_ACTIONS)
            obs, reward, done, info = game.step(action)

            episode_reward += reward
            steps += 1

            if render:
                game.on_draw()
                game.flip()

            # Print significant events
            if "kill" in info:
                print(f"  [Step {steps}] Enemy eliminated! Reward: +{config.PLAYER_KILL_REWARD}")
            if "death" in info:
                print(f"  [Step {steps}] Player caught! Reward: {config.DEATH_PENALTY}")
            if "win" in info:
                print(f"  [Step {steps}] Victory! All enemies eliminated!")
            if "timeout" in info:
                print(f"  [Step {steps}] Episode timeout reached.")

        print(f"\nEpisode {episode + 1} Summary:")
        print(f"  Total Steps: {steps}")
        print(f"  Total Reward: {episode_reward:.2f}")
        print(f"  Kills: {info['kills']}")
        print(f"  Enemies Remaining: {info['enemies_alive']}")
        print(f"  Player Survived: {info['player_alive']}")

    print("\n" + "="*60)
    print("Demo completed!")
    print("="*60 + "\n")

    if render:
        game.close()


def test_rl_interface():
    """
    Test the RL interface without rendering.
    Demonstrates how to use the environment for training.
    """
    print("\n" + "="*60)
    print("Testing RL Interface (Headless)")
    print("="*60 + "\n")

    # Create environment without rendering
    env = HunterAssassinEnv(render_mode=True)

    print("Environment Information:")
    print(f"  Observation Space Size: {env.get_observation_space_size()}")
    print(f"  Action Space Size: {env.get_action_space_size()}")
    print(f"  Max Steps per Episode: {config.MAX_STEPS_PER_EPISODE}")

    # Run a quick test episode
    print("\nRunning test episode...")
    obs = env.reset()
    print(f"  Initial observation shape: {obs.shape}")
    print(f"  Initial observation (first 10 values): {obs[:10]}")

    # Take a few random steps
    total_reward = 0
    for step in range(10):
        action = np.random.randint(0, env.get_action_space_size())
        obs, reward, done, info = env.step(action)
        total_reward += reward

        if done:
            print(f"\n  Episode ended at step {step + 1}")
            break

    print(f"\n  Reward after 10 steps: {total_reward:.2f}")
    print(f"  Final observation shape: {obs.shape}")

    env.close()

    print("\n" + "="*60)
    print("RL Interface Test Complete!")
    print("="*60)
    print("\nYou can now integrate this environment with your RL framework.")
    print("Example integration patterns:")
    print("  - Stable-Baselines3: Use a wrapper to convert to Gym interface")
    print("  - PyTorch/TensorFlow: Use env.step() and env.reset() directly")
    print("  - RLlib: Create a custom RLlib environment wrapper")
    print("="*60 + "\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Hunter Assassin - Game launcher and RL utilities",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--mode",
        type=str,
        default="play",
        choices=["play", "demo", "test"],
        help="Game mode: play (manual), demo (random actions), or test (RL interface walkthrough)",
    )
    parser.add_argument(
        "--no-render",
        action="store_true",
        help="Run without rendering (headless mode)",
    )
    parser.add_argument(
        "--episodes",
        type=int,
        default=3,
        help="Number of episodes for demo mode",
    )
    parser.add_argument(
        "--random-enemy-spawn",
        action="store_true",
        help="Spawn enemies at random positions instead of fixed positions",
    )

    subparsers = parser.add_subparsers(dest="command", help="Additional commands")

    train_parser = subparsers.add_parser(
        "train",
        help="Train the Simple Q-learning agent",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    train_parser.add_argument(
        "episodes",
        nargs="?",
        type=int,
        default=100,
        help="number of training episodes to run",
    )
    train_parser.add_argument(
        "--render",
        action="store_true",
        help="enable rendering during training (slower)",
    )
    train_parser.add_argument(
        "--model",
        type=str,
        default="trained_agent.pkl",
        metavar="PATH",
        help="file used to persist the trained agent",
    )
    train_parser.add_argument(
        "--no-model",
        action="store_true",
        help="do not load/save the agent to disk",
    )
    train_parser.add_argument(
        "--auto-save",
        action="store_true",
        help="persist the agent automatically after each episode",
    )
    train_parser.add_argument(
        "--speed",
        type=float,
        default=None,
        metavar="MULTIPLIER",
        help=f"override game speed multiplier when headless (default config.GAME_SPEED={getattr(config, 'GAME_SPEED', 1.0)})",
    )
    train_parser.add_argument(
        "--skip-test-prompt",
        action="store_true",
        help="do not prompt to test the agent after training",
    )
    train_parser.add_argument(
        "--random-enemy-spawn",
        action="store_true",
        help="spawn enemies at random positions instead of fixed positions",
    )

    test_parser = subparsers.add_parser(
        "test",
        help="Evaluate a trained agent",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    test_parser.add_argument(
        "episodes",
        nargs="?",
        type=int,
        default=5,
        help="number of test episodes to run",
    )
    test_parser.add_argument(
        "--model",
        type=str,
        default="trained_agent.pkl",
        metavar="PATH",
        help="path to a saved agent",
    )
    test_parser.add_argument(
        "--no-model",
        action="store_true",
        help="run with a fresh (untrained) agent",
    )
    test_parser.add_argument(
        "--speed",
        type=float,
        default=None,
        metavar="MULTIPLIER",
        help=f"override game speed multiplier when headless (default config.GAME_SPEED={getattr(config, 'GAME_SPEED', 1.0)})",
    )
    test_parser.add_argument(
        "--render",
        action="store_true",
        help="enable rendering during evaluation episodes",
    )
    test_parser.add_argument(
        "--random-enemy-spawn",
        action="store_true",
        help="spawn enemies at random positions instead of fixed positions",
    )

    return parser


def _run_game(args: argparse.Namespace) -> None:
    render = not args.no_render
    mode = args.mode
    random_enemy_spawn = getattr(args, 'random_enemy_spawn', False)

    if mode == "play":
        play_game(render=render, random_enemy_spawn=random_enemy_spawn)
    elif mode == "demo":
        run_demo(num_episodes=args.episodes, render=render, random_enemy_spawn=random_enemy_spawn)
    elif mode == "test":
        test_rl_interface()
    else:
        raise SystemExit(f"Unknown game mode: {mode}")


def _run_agent_training(args: argparse.Namespace) -> None:
    model_path: Optional[Union[str, Path]] = None if args.no_model else args.model
    auto_save = bool(args.auto_save)

    if auto_save and model_path is None:
        raise SystemExit("--auto-save requires specifying --model (or omit --no-model)")

    configured_speed = args.speed if args.speed is not None else getattr(config, "GAME_SPEED", 1.0)
    effective_speed = 1.0 if args.render else configured_speed
    random_enemy_spawn = getattr(args, 'random_enemy_spawn', False)

    trained_agent = train_agent(
        num_episodes=args.episodes,
        render=args.render,
        model_path=model_path,
        auto_save=auto_save,
        speed_multiplier=effective_speed,
        random_enemy_spawn=random_enemy_spawn,
    )

    if not args.skip_test_prompt:
        response = input("\nTest the trained agent? (y/n): ").strip().lower()
        if response in ("y", "yes"):
            test_agent(
                agent=trained_agent,
                num_episodes=5,
                model_path=model_path,
                render=True,
                speed_multiplier=1.0,
                random_enemy_spawn=random_enemy_spawn,
            )


def _run_agent_test(args: argparse.Namespace) -> None:
    model_path: Optional[Union[str, Path]] = None if args.no_model else args.model
    configured_speed = args.speed if args.speed is not None else getattr(config, "GAME_SPEED", 1.0)
    effective_speed = 1.0 if args.render else configured_speed
    random_enemy_spawn = getattr(args, 'random_enemy_spawn', False)
    test_agent(
        num_episodes=args.episodes,
        model_path=model_path,
        render=args.render,
        speed_multiplier=effective_speed,
        random_enemy_spawn=random_enemy_spawn,
    )


def main(argv: Optional[List[str]] = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "train":
        _run_agent_training(args)
    elif args.command == "test":
        _run_agent_test(args)
    else:
        _run_game(args)


if __name__ == "__main__":
    main()