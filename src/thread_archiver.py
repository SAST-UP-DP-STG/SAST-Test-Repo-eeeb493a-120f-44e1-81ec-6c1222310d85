#!/usr/bin/env python3
"""
Thread Archiver - Daily cron job to archive completed Slack threads.

Runs daily at 2:00 AM Israel time to:
1. Fetch all threads from the last 7 days
2. Filter threads with no activity in the last 24 hours
3. Save them to the vector store for future search
"""

import time
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from utilities.config import Config
from utilities.logger import logger
from thread_summary_store import ThreadSummaryStore


class ThreadArchiver:
    """Daily cron job to archive completed Slack threads."""

    def __init__(self):
        """Initialize the thread archiver."""
        self.slack_client = WebClient(token=Config.SLACK_CLIENT_TOKEN)
        self.thread_store = ThreadSummaryStore()
        self.scheduler = BackgroundScheduler()
        self.stats = {
            'threads_found': 0,
            'threads_filtered': 0,
            'threads_archived': 0,
            'threads_skipped': 0,
            'errors': 0
        }

    def calculate_time_windows(self) -> tuple:
        """Calculate time windows for thread fetching and filtering."""
        now = datetime.now(timezone.utc)

        # Look back 7 days for threads
        lookback_start = now - timedelta(days=7)

        # Only archive threads with no activity in last 24 hours
        inactive_cutoff = now - timedelta(hours=24)

        return lookback_start.timestamp(), inactive_cutoff.timestamp()

    def get_thread_history(self, channel_id: str, thread_ts: str, limit: int = None) -> List[Dict]:
        """Fetch the full thread history for context."""
        try:
            logger.debug(f"Fetching thread history for {thread_ts}")
            response = self.slack_client.conversations_replies(
                channel=channel_id,
                ts=thread_ts,
                limit=limit or Config.MAX_NUM_OF_MESSAGES_IN_CONTEXT
            )
            messages = response.get("messages", [])
            logger.debug(f"Retrieved {len(messages)} messages from thread {thread_ts}")
            return messages
        except SlackApiError as e:
            logger.error(f"Error fetching thread history for {thread_ts}: {e.response['error']}")
            self.stats['errors'] += 1
            return []

    def fetch_threads_from_channel(self, channel_id: str, lookback_start: float) -> List[Dict]:
        """Fetch all threads from a channel within the lookback period."""
        try:
            logger.info(f"Fetching threads from channel {channel_id} since {datetime.fromtimestamp(lookback_start)}")

            all_threads = []
            cursor = None

            while True:
                # Get channel history
                response = self.slack_client.conversations_history(
                    channel=channel_id,
                    oldest=str(lookback_start),
                    limit=200,
                    cursor=cursor
                )

                messages = response.get("messages", [])

                # Find thread parent messages
                thread_parents = [
                    msg for msg in messages
                    if msg.get('thread_ts') == msg.get('ts') and 'reply_count' in msg
                ]

                logger.debug(f"Found {len(thread_parents)} thread parents in this batch")

                # Get full thread history for each parent
                for parent_msg in thread_parents:
                    thread_ts = parent_msg['ts']
                    thread_messages = self.get_thread_history(channel_id, thread_ts)

                    if thread_messages and len(thread_messages) > 1:  # Skip single-message "threads"
                        thread_data = {
                            'channel_id': channel_id,
                            'thread_ts': thread_ts,
                            'messages': thread_messages,
                            'last_activity': float(max(msg.get('ts', '0') for msg in thread_messages))
                        }
                        all_threads.append(thread_data)
                        self.stats['threads_found'] += 1

                # Check if more pages
                if not response.get('has_more'):
                    break

                cursor = response.get('response_metadata', {}).get('next_cursor')

                # Rate limiting
                time.sleep(1.1)

            logger.info(f"Found {len(all_threads)} threads in channel {channel_id}")
            return all_threads

        except SlackApiError as e:
            logger.error(f"Error fetching threads from channel {channel_id}: {e.response['error']}")
            self.stats['errors'] += 1
            return []

    def is_thread_inactive(self, thread: Dict, inactive_cutoff: float) -> bool:
        """Check if thread has been inactive for 24+ hours."""
        last_activity = thread.get('last_activity', 0)
        return last_activity < inactive_cutoff

    def should_archive_thread(self, thread: Dict) -> bool:
        """Determine if thread should be archived based on content."""
        messages = thread.get('messages', [])

        # Must have at least 2 messages (actual conversation)
        if len(messages) < 2:
            return False

        # Check for meaningful interaction (user + bot/devops response)
        user_ids = set()
        has_bot_response = False
        has_devops_response = False

        for msg in messages:
            user_id = msg.get('user', '')
            user_ids.add(user_id)

            if user_id == Config.SLACK_BOT_MEMBER_ID:
                has_bot_response = True
            elif user_id in Config.DEVOPS_TEAM_MEMBERS_IDS:
                has_devops_response = True

        # Must have at least one regular user (not bot/devops)
        regular_users = user_ids - {Config.ASKDEVOPS_BOT_ID, Config.SLACK_BOT_MEMBER_ID} - set(Config.DEVOPS_TEAM_MEMBERS_IDS)
        has_regular_user = len(regular_users) > 0

        # Archive if: regular user + (bot OR devops response)
        return has_regular_user and (has_bot_response or has_devops_response)

    def archive_thread(self, thread: Dict) -> bool:
        """Archive a single thread to the vector store."""
        try:
            channel_id = thread['channel_id']
            thread_ts = thread['thread_ts']
            messages = thread['messages']

            # Check if already archived
            existing = self.thread_store.get_thread_by_ts(channel_id, thread_ts)
            if existing:
                logger.debug(f"Thread {thread_ts} already archived, skipping")
                self.stats['threads_skipped'] += 1
                return True

            # Archive to vector store
            success = self.thread_store.add_thread(channel_id, thread_ts, messages)

            if success:
                self.stats['threads_archived'] += 1
                logger.debug(f"Successfully archived thread {thread_ts}")
                return True
            else:
                logger.error(f"Failed to archive thread {thread_ts}")
                self.stats['errors'] += 1
                return False

        except Exception as e:
            logger.error(f"Error archiving thread {thread.get('thread_ts', 'unknown')}: {e}")
            self.stats['errors'] += 1
            return False

    def run_daily_archive(self):
        """Main daily archiving process."""
        logger.info("Starting daily thread archiving job...")

        # Reset stats
        self.stats = {k: 0 for k in self.stats.keys()}

        try:
            # Calculate time windows
            lookback_start, inactive_cutoff = self.calculate_time_windows()

            logger.info(f"Looking for threads since: {datetime.fromtimestamp(lookback_start)}")
            logger.info(f"Inactive cutoff: {datetime.fromtimestamp(inactive_cutoff)}")

            channel_id = Config.ALLOWED_CHANNELS[0]
            logger.info(f"Processing channel: {channel_id}")

            # Fetch all threads from this channel
            threads = self.fetch_threads_from_channel(channel_id, lookback_start)

            # Filter inactive threads
            inactive_threads = [
                thread for thread in threads
                if self.is_thread_inactive(thread, inactive_cutoff)
            ]

            logger.info(f"Found {len(inactive_threads)} inactive threads (out of {len(threads)} total)")

            # Filter threads worth archiving
            valuable_threads = [
                thread for thread in inactive_threads
                if self.should_archive_thread(thread)
            ]

            self.stats['threads_filtered'] += len(valuable_threads)
            logger.info(f"Archiving {len(valuable_threads)} valuable threads")

            # Archive each thread
            for thread in valuable_threads:
                self.archive_thread(thread)

                # Rate limiting between archives
                time.sleep(0.1)

            # Print final statistics
            self.print_archive_stats()

        except Exception as e:
            logger.error(f"Error during daily archive: {e}")
            self.stats['errors'] += 1

    def print_archive_stats(self):
        """Print archiving statistics."""
        logger.info(
            "Daily Archive Complete: "
            f"Threads found: {self.stats['threads_found']}, "
            f"Threads filtered: {self.stats['threads_filtered']}, "
            f"Threads archived: {self.stats['threads_archived']}, "
            f"Threads skipped (already exist): {self.stats['threads_skipped']}, "
            f"Errors: {self.stats['errors']}"
        )

    def start(self):
        """Start the thread archiver with daily scheduling."""
        # Schedule daily at 2:00 AM Israel time (Asia/Jerusalem timezone)
        trigger = CronTrigger(hour=2, minute=0, timezone='Asia/Jerusalem')

        self.scheduler.add_job(
            func=self.run_daily_archive,
            trigger=trigger,
            id='daily_thread_archive',
            name='Daily Thread Archive Job'
        )

        self.scheduler.start()
        logger.info("Thread archiver started - scheduled daily at 2:00 AM Israel time")

        # logger.info("Running startup archive job to catch missed threads...")
        # self.run_daily_archive()

    def stop(self):
        """Stop the scheduler."""
        if self.scheduler.running:
            self.scheduler.shutdown()
            logger.info("Thread archiver stopped")


# For running as standalone script
if __name__ == "__main__":
    archiver = ThreadArchiver()
    archiver.start()

    try:
        # Keep the script running
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        logger.info("Shutting down thread archiver...")
        archiver.stop()
