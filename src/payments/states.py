from abc import ABC, abstractmethod

from .schemas import PaymentStatus


class InvalidPaymentTransition(Exception):
    pass


class PaymentState(ABC):

    @abstractmethod
    def can_transition_to(self, new_state: PaymentStatus) -> bool:
        pass


class InitiatedState(PaymentState):

    def can_transition_to(self, new_state):
        return new_state in {
            PaymentStatus.FUNDS_HELD,
            PaymentStatus.REJECTED,
        }


class FundsHeldState(PaymentState):

    def can_transition_to(self, new_state):
        return new_state in {
            PaymentStatus.SENT_TO_BILLER,
            PaymentStatus.FAILED,
            PaymentStatus.UNKNOWN,
        }


class SentToBillerState(PaymentState):

    def can_transition_to(self, new_state):
        return new_state in {
            PaymentStatus.COMPLETED,
            PaymentStatus.FAILED,
            PaymentStatus.UNKNOWN,
        }


class UnknownState(PaymentState):

    def can_transition_to(self, new_state):
        return new_state in {
            PaymentStatus.COMPLETED,
            PaymentStatus.FAILED,
        }


class CompletedState(PaymentState):

    def can_transition_to(self, new_state):
        return new_state in {
            PaymentStatus.REFUNDED,
        }


class FailedState(PaymentState):

    def can_transition_to(self, new_state):
        return False


class RejectedState(PaymentState):

    def can_transition_to(self, new_state):
        return False


class RefundedState(PaymentState):

    def can_transition_to(self, new_state):
        return False


class PaymentStateMachine:

    states = {
        PaymentStatus.INITIATED: InitiatedState(),
        PaymentStatus.FUNDS_HELD: FundsHeldState(),
        PaymentStatus.SENT_TO_BILLER: SentToBillerState(),
        PaymentStatus.UNKNOWN: UnknownState(),
        PaymentStatus.COMPLETED: CompletedState(),
        PaymentStatus.FAILED: FailedState(),
        PaymentStatus.REJECTED: RejectedState(),
        PaymentStatus.REFUNDED: RefundedState(),
    }

    def __init__(self, initial_state):
        self.current_state = PaymentStatus(initial_state)

    def transition_to(self, new_state):

        new_state = PaymentStatus(new_state)

        current_handler = self.states[self.current_state]

        if not current_handler.can_transition_to(new_state):
            raise InvalidPaymentTransition(
                f"Cannot move payment from "
                f"{self.current_state.value} to {new_state.value}"
            )

        old_state = self.current_state
        self.current_state = new_state

        return old_state, new_state