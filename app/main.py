from app.config.settings import get_settings


def main() -> None:
    settings = get_settings()
    print(
        {
            "trading_mode": settings.trading_mode,
            "watchlist": settings.watchlist,
            "timezone": settings.timezone,
            "database_url": settings.database_url,
        }
    )


if __name__ == "__main__":
    main()
