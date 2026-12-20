"""Label household objects, train a CPU detector, or clear its checkpoint."""

import argparse

from .training_data import reset_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("app", help="open the combined vision workspace")
    label = commands.add_parser("label", help="open the camera labeler")
    label.add_argument("--split", choices=("train", "val"), default="train")
    label.add_argument("--no-suggestions", action="store_true", help="draw all boxes manually")
    fit = commands.add_parser("fit", help="fine-tune a new detector from pretrained weights")
    fit.add_argument("--epochs", default=8, type=int)
    commands.add_parser("reset-model", help="delete the trained checkpoint and keep labeled frames")
    args = parser.parse_args()

    if args.command == "app":
        from .labeler import label_frames
        label_frames("train", True)
    elif args.command == "label":
        from .labeler import label_frames
        label_frames(args.split, not args.no_suggestions)
    elif args.command == "fit":
        if args.epochs < 1:
            parser.error("--epochs must be at least 1")
        from .training_model import train_model
        train_model(args.epochs)
    else:
        if reset_model():
            print("Removed the trained model. Labeled frames are still available.")
        else:
            print("No trained model to remove.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        raise SystemExit(str(error)) from None
