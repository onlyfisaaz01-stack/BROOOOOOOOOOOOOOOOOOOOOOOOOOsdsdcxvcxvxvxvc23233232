"""Configuration for service buttons and messages.

Each service can define:
    * button_text: the label that appears in the inline keyboard.
    * display_name: user-facing name for confirmation messages.
    * messages: ordered list of MessageConfig instances that will be sent
      sequentially when a user taps the button. Add, remove, or rearrange
      entries here to control the conversation flow for that service.
    * confirmation_template: optional custom confirmation template that accepts
      the placeholders {order_id}, {service}, and {details}. If omitted, the
      default template in bot.py is used.

Every MessageConfig can optionally request a reply from the user. When
``requires_response`` is set to ``True``, the bot pauses after sending the
message and waits for the user's answer before continuing to the next entry in
``messages``. Use ``response_label`` to control how the answer is shown in the
final confirmation summary.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class MessageConfig:
    """Represents a single message to send to the user."""

    text: str
    parse_mode: Optional[str] = 'Markdown'
    requires_response: bool = False
    response_key: Optional[str] = None
    response_label: Optional[str] = None
    expects_photo: bool = False


@dataclass(frozen=True)
class ServiceConfig:
    """Configuration describing a service option in the bot menu."""

    button_text: str
    display_name: str
    messages: List[MessageConfig] = field(default_factory=list)
    confirmation_template: Optional[str] = None
    show_in_main_menu: bool = True
    submenu_options: Optional[List[str]] = None
    submenu_message: Optional[str] = None
    image_filename: Optional[str] = None


SERVICES: Dict[str, ServiceConfig] = {
    'doordash': ServiceConfig(
        button_text="🍽️ Doordash",
        display_name="Doordash",
        messages=[
            MessageConfig(
                text="""Doordash delivery

50%OFF ($70 Minimum Subtotal)

No Fast Food Stores .(Make Ticket in Fast Food instead)

Restaurants only""",
            ),
            MessageConfig(
                text="Name?",
                requires_response=True,
                response_key="customer_name",
                response_label="Name",
            ),
            MessageConfig(
                text="Delivery address?\nFormat Example: 1234 pacman rd , Apt 1 , Queens ,NY ,1000",
                requires_response=True,
                response_key="delivery_address",
                response_label="Delivery Address",
            ),
            MessageConfig(
                text="Restaurant Name?",
                requires_response=True,
                response_key="restaurant_name",
                response_label="Restaurant Name",
            ),
            MessageConfig(
                text="Cart Screenshot of items with total value:",
                requires_response=True,
                response_key="cart_screenshot",
                response_label="Cart Screenshot",
                expects_photo=True,
                parse_mode=None,
            ),
        ],
    ),
    'ubereats': ServiceConfig(
        button_text="🍱 Ubereats",
        display_name="Ubereats",
        image_filename='ubereats.jpg',
        messages=[
            MessageConfig(
                text="""Ubereats Delivery 

50%OFF ($70 Minimum Subtotal)

No Fast Food Stores .(Make Ticket in Fast Food instead)

Restaurants only""",
            ),
            MessageConfig(
                text="Name?",
                requires_response=True,
                response_key="customer_name",
                response_label="Name",
            ),
            MessageConfig(
                text="Delivery address?\nFormat Example: 1234 pacman rd , Apt 1 , Queens ,NY ,1000",
                requires_response=True,
                response_key="delivery_address",
                response_label="Delivery Address",
            ),
            MessageConfig(
                text="Restaurant Name?",
                requires_response=True,
                response_key="restaurant_name",
                response_label="Restaurant Name",
            ),
            MessageConfig(
                text="Cart Screenshot of items with total value:",
                requires_response=True,
                response_key="cart_screenshot",
                response_label="Cart Screenshot",
                expects_photo=True,
                parse_mode=None,
            ),
        ],
    ),
    'dine_in': ServiceConfig(
        button_text="🍷 Dine-In",
        display_name="Dine-In",
        image_filename='Dine-In.jpg',
        messages=[
            MessageConfig(
                text="""Dine-in Restaurants 50% OFF
$100 Minimum 
Any restaurant with QR Receipt is Doable""",
            ),
            MessageConfig(
                text="Restaurant Name?",
                requires_response=True,
                response_key="restaurant_name",
                response_label="Restaurant Name",
            ),
        ],
    ),
    'movies': ServiceConfig(
        button_text="🎬 Movies",
        display_name="Movies",
        submenu_options=['movies_regal', 'movies_amc', 'movies_cinemark'],
        submenu_message="""🎞️ *Movie Tickets*

Choose a theater to get started.""",
        image_filename='Movies.jpg',
    ),
    'movies_regal': ServiceConfig(
        button_text="👑 Regal",
        display_name="Regal",
        show_in_main_menu=False,
        image_filename='Movies.jpg',
        messages=[
            MessageConfig(
                text="""Regal 
50% OFF 
Min Cart $100
Concessions""",
            ),
            MessageConfig(
                text="What Date and time?",
                requires_response=True,
                response_key="date_time",
                response_label="Date and Time",
            ),
            MessageConfig(
                text="Amount of Tickets?",
                requires_response=True,
                response_key="ticket_amount",
                response_label="Ticket Amount",
            ),
            MessageConfig(
                text="What Concessions (Food) Would you like to add?",
                requires_response=True,
                response_key="concessions",
                response_label="Concessions",
            ),
        ],
    ),
    'movies_amc': ServiceConfig(
        button_text="🍿 AMC",
        display_name="AMC",
        show_in_main_menu=False,
        image_filename='Movies.jpg',
        messages=[
            MessageConfig(
                text="""AMC
50% OFF
Min Cart $100""",
            ),
            MessageConfig(
                text="What Date and time?",
                requires_response=True,
                response_key="date_time",
                response_label="Date and Time",
            ),
            MessageConfig(
                text="Amount of Tickets?",
                requires_response=True,
                response_key="ticket_amount",
                response_label="Ticket Amount",
            ),
        ],
    ),
    'movies_cinemark': ServiceConfig(
        button_text="🎥 Cinemark",
        display_name="Cinemark",
        show_in_main_menu=False,
        image_filename='Movies.jpg',
        messages=[
            MessageConfig(
                text="""Cinemark 
50% OFF
Min Cart $100""",
            ),
            MessageConfig(
                text="What Date and time?",
                requires_response=True,
                response_key="date_time",
                response_label="Date and Time",
            ),
            MessageConfig(
                text="Amount of Tickets?",
                requires_response=True,
                response_key="ticket_amount",
                response_label="Ticket Amount",
            ),
        ],
    ),
    'fast_food_pickup': ServiceConfig(
        button_text="🍔 Fast Food Pickup",
        display_name="Fast Food Pickup",
        image_filename='Fast Food Pickup.jpg',
        messages=[
            MessageConfig(
                text=""" Fastfood 

Fast Food Pickup 50% OFF

Pickup/delivery 
$60 Min Cart

List 

• McDonald’s
• Wendy’s
• Burger King
• KFC
• Taco Bell
• Subway
• Chick-fil-A
• Domino’s
• Pizza Hut
• Popeyes
• Sonic Drive-In
• Jack in the Box
• Carl’s Jr.
• Hardee’s
• Jollibee
• Chipotle
• Five Guys
• Raising Cane’s
• Dairy Queen
• Arby’s
• Jimmy John’s
• Jersey Mike’s
• Panera Bread
• In-N-Out
• Shake Shack
• White Castle
• Church’s Chicken
• El Pollo Loco
• Wingstop
• Little Caesars
• Blaze Pizza
• Papa John’s
• Culver’s
• Whataburger
• Bojangles
• Zaxby’s
• Checkers/Rally’s
• Del Taco
• Qdoba
• Moe’s Southwest Grill
• Panda Express
• Smashburger
• Tropical Smoothie Cafe
• Auntie Anne’s
• Cinnabon
• Krispy Kreme
• Tim Hortons (U.S. locations)
• Wienerschnitzel
• Freddy’s Frozen Custard & Steakburgers
• Portillo’s

If you have any other Food place inquire in the ticket!""",
            ),
            MessageConfig(
                text="Name ?",
                requires_response=True,
                response_key="customer_name",
                response_label="Name",
            ),
            MessageConfig(
                text="Restaurant Name?",
                requires_response=True,
                response_key="restaurant_name",
                response_label="Restaurant Name",
            ),
            MessageConfig(
                text=" Store Address for Pickup?\nFormat Example: 1234 pacman rd , Apt 1 , Queens ,NY ,1000",
                requires_response=True,
                response_key="pickup_address",
                response_label="Store Address",
            ),
            MessageConfig(
                text=" Cart Screenshot of items with total value:",
                requires_response=True,
                response_key="cart_screenshot",
                response_label="Cart Screenshot",
                expects_photo=True,
                parse_mode=None,
            ),
        ],
    ),
    'airbnb': ServiceConfig(
        button_text="🏡 Airbnb",
        display_name="Airbnb",
        image_filename='airbnb.jpg',
        messages=[
            MessageConfig(
                text="""$400 Min | 50% OFF
100% Safe 
Can be done 1 day in advanced 
Need Verified Airbnb Account details""",
            ),
            MessageConfig(
                text="Property details? Include any Links",
                requires_response=True,
                response_key="property_details",
                response_label="Property Details",
            ),
            MessageConfig(
                text="Check in & Checkout dates ?",
                requires_response=True,
                response_key="stay_dates",
                response_label="Check-in & Checkout",
            ),
            MessageConfig(
                text="What is the Final Amount?",
                requires_response=True,
                response_key="final_amount",
                response_label="Final Amount",
            ),
        ],
    ),
    'hotels': ServiceConfig(
        button_text="🏨 Hotels",
        display_name="Hotels",
        image_filename='Hotels.jpg',
        messages=[
            MessageConfig(
                text="""$300 Min | 50% OFG
Same day booking
Booking upto 3 days in advance
100% Safe 
Room will be under your name

Expedia, Priceline & Booking.com""",
            ),
            MessageConfig(
                text="Hotel Name ?",
                requires_response=True,
                response_key="hotel_name",
                response_label="Hotel Name",
            ),
            MessageConfig(
                text="What room?",
                requires_response=True,
                response_key="room_type",
                response_label="Room",
            ),
            MessageConfig(
                text="First & Last Name ?",
                requires_response=True,
                response_key="guest_name",
                response_label="First & Last Name",
            ),
            MessageConfig(
                text="Email address?",
                requires_response=True,
                response_key="email",
                response_label="Email",
            ),
            MessageConfig(
                text="What dates are you staying?",
                requires_response=True,
                response_key="stay_dates",
                response_label="Stay Dates",
            ),
            MessageConfig(
                text="How much is the total?",
                requires_response=True,
                response_key="total_amount",
                response_label="Total Amount",
            ),
        ],
    ),
    'cruise': ServiceConfig(
        button_text="🚢 Cruise",
        display_name="Cruise",
        image_filename='Cruse.jpg',
        messages=[
            MessageConfig(
                text="""Cruise Vacations | 50% OFF
Domestic & International sailings
Major cruise lines available
Book up to 5 days in advance""",
            ),
            MessageConfig(
                text="Cruise line and ship name?",
                requires_response=True,
                response_key="cruise_line",
                response_label="Cruise Line",
            ),
            MessageConfig(
                text="Departure & return dates?",
                requires_response=True,
                response_key="sailing_dates",
                response_label="Sailing Dates",
            ),
            MessageConfig(
                text="Passenger names and DOBs?",
                requires_response=True,
                response_key="passenger_details",
                response_label="Passenger Details",
            ),
            MessageConfig(
                text="What is the Final Amount?",
                requires_response=True,
                response_key="final_amount",
                response_label="Final Amount",
            ),
        ],
    ),
    'flights': ServiceConfig(
        button_text="✈️ Flights",
        display_name="Flights",
        image_filename='Flights.jpg',
        messages=[
            MessageConfig(
                text="""$300 Min | 50% OFF
Domestic & International 
JetBlue, Spirit, Frontier, Southwest, American Airlines, United, Delta etc.
100% Safe 
Book up to 5 days in Advanced""",
            ),
            MessageConfig(
                text="First and Last name?",
                requires_response=True,
                response_key="passenger_name",
                response_label="First & Last Name",
            ),
            MessageConfig(
                text="Date of birth?",
                requires_response=True,
                response_key="dob",
                response_label="Date of Birth",
            ),
            MessageConfig(
                text="Email address?",
                requires_response=True,
                response_key="email",
                response_label="Email",
            ),
            MessageConfig(
                text="Phone number?",
                requires_response=True,
                response_key="phone",
                response_label="Phone Number",
            ),
            MessageConfig(
                text="Travel dates ?",
                requires_response=True,
                response_key="travel_dates",
                response_label="Travel Dates",
            ),
            MessageConfig(
                text="How much is the total?",
                requires_response=True,
                response_key="total_amount",
                response_label="Total Amount",
            ),
        ],
    ),
    'events': ServiceConfig(
        button_text="🎟️ Events",
        display_name="Events",
        messages=[
            MessageConfig(
                text="""$100 Min | 50% OFF
Six Flags 
Disney 
City passes 
Zoo tickets 
Aquarium tickets 
Concert tickets 
Many more just ask !""",
            ),
            MessageConfig(
                text="What Date and Time ?",
                requires_response=True,
                response_key="date_time",
                response_label="Date & Time",
            ),
            MessageConfig(
                text="How many Tickets?",
                requires_response=True,
                response_key="ticket_quantity",
                response_label="Ticket Quantity",
            ),
            MessageConfig(
                text="What Event?",
                requires_response=True,
                response_key="event_name",
                response_label="Event",
            ),
            MessageConfig(
                text="How much is the total?",
                requires_response=True,
                response_key="total_amount",
                response_label="Total Amount",
            ),
        ],
    ),
    'ikea': ServiceConfig(
        button_text="🪑 IKEA",
        display_name="IKEA",
        image_filename='IKEA.jpg',
        messages=[
            MessageConfig(
                text="""$300 Min | 50% OFF
Delivery & Pickup 
Time frame: 24-48hr""",
            ),
            MessageConfig(
                text="Name",
                requires_response=True,
                response_key="customer_name",
                response_label="Name",
            ),
            MessageConfig(
                text="Pickup location? (Y/N)",
                requires_response=True,
                response_key="pickup_location",
                response_label="Pickup Location",
            ),
            MessageConfig(
                text="Delivery location? (Y/N)",
                requires_response=True,
                response_key="delivery_location",
                response_label="Delivery Location",
            ),
            MessageConfig(
                text="How much is the total?",
                requires_response=True,
                response_key="total_amount",
                response_label="Total Amount",
            ),
        ],
    ),
    'car_rentals': ServiceConfig(
        button_text="🚗 Car Rentals",
        display_name="Car rentals",
        image_filename='Avis.jpg',
        messages=[
            MessageConfig(
                text="""300$ Min | 50% OFF 
Budget or Avis 
Must have Clean Rental history 
Must have CC to pay rental deposit""",
            ),
            MessageConfig(
                text="Name Listed on DL?",
                requires_response=True,
                response_key="dl_name",
                response_label="Name on DL",
            ),
            MessageConfig(
                text="Pickup & Return Time/Date ?",
                requires_response=True,
                response_key="pickup_return",
                response_label="Pickup & Return",
            ),
            MessageConfig(
                text="More information needed:",
                requires_response=True,
                response_key="additional_info",
                response_label="Additional Info",
            ),
            MessageConfig(
                text="Insurance ( Y/N)",
                requires_response=True,
                response_key="insurance",
                response_label="Insurance",
            ),
            MessageConfig(
                text="DOB:",
                requires_response=True,
                response_key="dob",
                response_label="DOB",
            ),
            MessageConfig(
                text="Email address?",
                requires_response=True,
                response_key="email",
                response_label="Email",
            ),
            MessageConfig(
                text=" Please mention if you need any extras ?",
                requires_response=True,
                response_key="extras",
                response_label="Extras",
            ),
            MessageConfig(
                text=" What is the Final Total?",
                requires_response=True,
                response_key="final_total",
                response_label="Final Total",
            ),
        ],
    ),
    'eventbrite': ServiceConfig(
        button_text="🗓️ Eventbrite",
        display_name="Eventbrite",
        image_filename='evenbrite.jpg',
        messages=[
            MessageConfig(
                text="""100$ Min | 50% OFF
Event Must be within 3 days""",
            ),
            MessageConfig(
                text="What Date and Time ?",
                requires_response=True,
                response_key="date_time",
                response_label="Date & Time",
            ),
            MessageConfig(
                text="Name ?",
                requires_response=True,
                response_key="customer_name",
                response_label="Name",
            ),
            MessageConfig(
                text="Email adress?",
                requires_response=True,
                response_key="email",
                response_label="Email",
            ),
            MessageConfig(
                text="Phone number?",
                requires_response=True,
                response_key="phone",
                response_label="Phone Number",
            ),
            MessageConfig(
                text="Event ID & PW?",
                requires_response=True,
                response_key="event_credentials",
                response_label="Event ID & PW",
            ),
        ],
    ),
    'amtrak_bus': ServiceConfig(
        button_text="🚌 Amtrak/Bus",
        display_name="Amtrak/Bus",
        image_filename='Amtrak bus.jpg',
        messages=[
            MessageConfig(
                text="""$100 Min | 50% OFF 
Amtrak,buses ,trains ,all works""",
            ),
            MessageConfig(
                text="What Date and time?",
                requires_response=True,
                response_key="date_time",
                response_label="Date & Time",
            ),
            MessageConfig(
                text="First and last name?",
                requires_response=True,
                response_key="traveler_name",
                response_label="First & Last Name",
            ),
            MessageConfig(
                text="Email address?",
                requires_response=True,
                response_key="email",
                response_label="Email",
            ),
            MessageConfig(
                text=" Phone Number?",
                requires_response=True,
                response_key="phone",
                response_label="Phone Number",
            ),
            MessageConfig(
                text="What is the Final Total?",
                requires_response=True,
                response_key="final_total",
                response_label="Final Total",
            ),
        ],
    ),
    'theme_park': ServiceConfig(
        button_text="🎡 Theme Park",
        display_name="Theme Park",
        image_filename='Themepark.jpg',
        messages=[
            MessageConfig(
                text="""200$ Min | 50% OFF 

Six Flags 

Disney world 

SeaWorld 

Lego Land 

Sesame Place 

Nickelodeon Universe 

Hershey Park 

Safari Park 

Zoos 

Waterparks 

All National Parks  

Many more just ask !""",
            ),
            MessageConfig(
                text="What Event ?",
                requires_response=True,
                response_key="event",
                response_label="Event",
            ),
            MessageConfig(
                text="What Date and Time ?",
                requires_response=True,
                response_key="date_time",
                response_label="Date & Time",
            ),
            MessageConfig(
                text="What is the Final Total?",
                requires_response=True,
                response_key="final_total",
                response_label="Final Total",
            ),
            MessageConfig(
                text="first and last name?",
                requires_response=True,
                response_key="customer_name",
                response_label="First & Last Name",
            ),
            MessageConfig(
                text="Email address?",
                requires_response=True,
                response_key="email",
                response_label="Email",
            ),
        ],
    ),
    'bestbuy': ServiceConfig(
        button_text="🛍️ Bestbuy",
        display_name="Bestbuy",
        image_filename='BestBuy.jpg',
        messages=[
            MessageConfig(
                text="""$300 Min | 40% OFF 
Need an Account with purchase history 
Max order $1000""",
            ),
            MessageConfig(
                text="Account details?",
                requires_response=True,
                response_key="account_details",
                response_label="Account Details",
            ),
            MessageConfig(
                text="Product link?",
                requires_response=True,
                response_key="product_link",
                response_label="Product Link",
            ),
            MessageConfig(
                text="Store Address?",
                requires_response=True,
                response_key="store_address",
                response_label="Store Address",
            ),
            MessageConfig(
                text="What is the final amount?",
                requires_response=True,
                response_key="final_amount",
                response_label="Final Amount",
            ),
        ],
    ),
    'gift_cards': ServiceConfig(
        button_text="🎭 Gift Cards",
        display_name="Gift Cards",
        image_filename='GiftCard.jpg',
        messages=[
            MessageConfig(
                text="""$100-1000$ | 40% OFF 
Visa gift card 
Master gift card""",
            ),
            MessageConfig(
                text="which gift card you want to order",
                requires_response=True,
                response_key="card_type",
                response_label="Gift Card",
            ),
            MessageConfig(
                text="what the ammount?",
                requires_response=True,
                response_key="card_amount",
                response_label="Amount",
            ),
        ],
    ),
}
